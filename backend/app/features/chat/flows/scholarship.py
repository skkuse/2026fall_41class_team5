"""Flow C: scholarships -> candidates, what is confirmed vs. still to check, earliest deadline.

Candidates are stored notices whose title holds 장학 and that are still open on the demo day (title not marked
마감/완료, `RealNotice.deadline` absent or >= today). Conditions come from the body's 지원자격/선발대상 section by
rules (`notice_text`); the app never claims eligibility: every row says 자격 확인 필요. Facts the student tells us
(학부/대학원, 재학/휴학, 다음 학기 계획) live in `ctx.state` for this conversation only; the profile is read but never
sent to the LLM. "그중 제일 빨리 마감하는 건?" compares only the candidates shown in the previous turn.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from app.campus_life.notices import load_verification
from app.features.notices.repo import NoticeStore, RealNotice

from . import llm
from . import notice_text as T
from .base import FlowContext, FlowReply
from .recent_notices import window as posted_window

_START = re.compile(r"장학")
_OTHER = re.compile(r"시간표|동아리|오늘\s*(?:뭐|할|일정)")
_EARLIEST = re.compile(
    r"(?:제일|(?<!국)가장|먼저|빨리|빠른|임박|급한).{0,12}(?:마감|끝|신청)|마감.{0,6}(?:빠른|임박|먼저|가까운)"
)
_FOREIGN = re.compile(r"시간표|동아리|오늘|졸업까지|학점|수업|강의|과목|학과진입|수강신청|기숙사|날씨|공지")
_WHEN = re.compile(r"언제까지|언제\s*마감|마감(?:일|이)?\s*(?:은|이)?\s*(?:언제|며칠)|며칠까지|링크|어디서\s*신청")
_STATEMENT = re.compile(r"이고|이야|이에요|예요|입니다|예정|계획|할\s*거|갈\s*거|하려고|가려고|인데|중이")

# "국가장학금 마감 언제야?": a named scholarship must never be answered with a different one
_NAMED_ASK = re.compile(r"언제|마감|며칠|신청\s*기간|접수")
_ATTACHED = re.compile(r"([가-힣A-Za-z]{2,})장학")
_SPACED = re.compile(r"([가-힣A-Za-z]{2,})\s+장학")
_NOT_A_NAME = {"해당", "관련", "각종", "무슨", "어떤", "이런", "그런", "학부", "대학원", "대학원생", "재학생", "휴학생"}

LEVELS = {"undergrad": "학부", "grad": "대학원"}
ENROLLS = {"enrolled": "재학 중", "leave": "휴학 중"}
PLANS = {"enrolled": "다음 학기 재학", "leave": "다음 학기 휴학 예정", "exchange": "다음 학기 교환학생 예정",
         "graduate": "졸업 예정"}  # fmt: skip

_CHECKS = (
    ("성적 기준", re.compile(r"평점|성적|GPA|백분율|우수")),
    ("소득·가정형편", re.compile(r"소득|가정형편|저소득|기초생활|차상위|경제적")),
    ("국적", re.compile(r"국적|외국인|재일|재외|Korean|Foreign", re.I)),
    ("지역·가족 조건", re.compile(r"지역|동문회|출신|거주|농업인|보훈")),
    ("나이", re.compile(r"만\s*\d+\s*세|출생")),
    ("계열·전공", re.compile(r"이공계|계열(?!\s*구분)|전공(?!\s*무관)")),
    ("학년·잔여 학기", re.compile(r"\d\s*학년|잔여\s*학기|정규학기|학기\s*이상")),
    ("어학 성적", re.compile(r"TOPIK|HSK|토익|TOEIC|어학", re.I)),
    ("등록금 장학 수혜", re.compile(r"등록금을?\s*전액")),
)
_UNDERGRAD = re.compile(r"학부|대학생")
_ENROLLED = re.compile(r"재학생|재학\s*중|재학중")
_GRAD = re.compile(r"대학원|석사|박사")
_BLOCK = re.compile(r"지원\s*불가|지원\s*不|선발\s*대상\s*아님|대상\s*아님|지원할\s*수\s*없")
_LIMIT = re.compile(r"불가|아님|제한|중단|不|제외|취소|없음")
_EXCHANGE = re.compile(r"교환\s*학생|교환학생|파견")
_ABROAD = re.compile(r"휴학|해외|외국")
_LEAVE = re.compile(r"휴학")


@dataclass
class Candidate:
    notice: RealNotice
    label: str  # 원문 확인됨 / 원문 미확인
    confirmed: list[str] = field(default_factory=list)
    check: list[str] = field(default_factory=list)
    blocked: str | None = None  # a body line that rules the student out (quoted)
    targets_exchange: bool = False


def parse_facts(text: str) -> dict:
    """Rules: 학부/대학원, 재학/휴학 now, next-term plan. Only what the text states."""
    facts: dict = {}
    if _GRAD.search(text):
        facts["level"] = "grad"
    elif re.search(r"학부|대학생", text):
        facts["level"] = "undergrad"
    future = re.search(r"예정|계획|갈\s*거|할\s*거|가려|하려|다음\s*학기|내년", text)
    if _EXCHANGE.search(text):
        facts["plan"] = "exchange"
    elif re.search(r"휴학", text) and future:
        facts["plan"] = "leave"
    elif re.search(r"졸업", text) and future:
        facts["plan"] = "graduate"
    if re.search(r"휴학\s*(?:중|생|했)", text) and facts.get("plan") != "leave":
        facts["enroll"] = "leave"
    elif re.search(r"재학", text):
        facts["enroll"] = "enrolled"
    return facts


def _short(title: str) -> str:
    name = re.sub(r"^(?:\s*[\[(][^\])]*[\])]\s*)+", "", title)
    name = re.sub(r"^20\d{2}\s*(?:학년도|년도|년)\s*", "", name)
    name = re.sub(r"\s*[(\[]\s*~.*$", "", name)
    return T.clip(name, 40)


def _profile(user_id: str) -> dict:
    try:
        from app.features.timetable.service import _profile as read

        return read(user_id) or {}
    except Exception:  # noqa: BLE001 - no profile is a normal state here
        return {}


class ScholarshipFlow:
    name = "scholarship"

    def __init__(self, store: NoticeStore | None = None, profile: Callable[[str], dict] | None = None):
        self._store = store
        self._profile = profile or _profile

    @property
    def store(self) -> NoticeStore:
        return self._store or NoticeStore()

    def starts(self, text: str) -> bool:
        if posted_window(text, date.today()):
            return False  # "오늘 올라온 장학 공지" is a posted-date question
        return bool(_START.search(text or "")) and not _OTHER.search(text or "")

    # ---- turns ----------------------------------------------------------------------------------------------
    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        start = self.starts(text)
        if not (start or ctx.active):
            return None
        if not self.store.available():
            return None  # no notices DB at all (fixture/dev mode): the general agent answers from its own data
        if not start and _FOREIGN.search(text):
            return None  # another flow's topic: the router tries its starts() next
        if _NAMED_ASK.search(text) and not _EARLIEST.search(text) and (named := self._named(text)):
            return self._about_one(ctx, *named)
        if _EARLIEST.search(text) and (ctx.state.get("shown") is not None or start):
            return self._earliest(ctx)
        if not start and ctx.state.get("shown") is not None and _WHEN.search(text):
            return self._when(ctx)
        facts, mode = parse_facts(text), "none"
        if not facts and ctx.active and not start and _STATEMENT.search(text):
            facts, mode = self._llm_facts(text)
        if not start and not facts:
            return None  # an active conversation moved on to something else
        known = dict(ctx.state.get("facts") or {})
        known.update(facts)
        ctx.state["facts"] = known
        return self._list(ctx, known, mode, updated=bool(facts) and not start)

    def _llm_facts(self, text: str) -> tuple[dict, str]:
        masked = re.sub(r"\d{5,}", "#", T._EMAIL.sub("[email]", text))[:300]
        system = (
            "Extract a Korean student's status from the text as JSON with optional keys: "
            f"level in {list(LEVELS)}, enroll in {list(ENROLLS)}, plan in {list(PLANS)}. Omit unknown keys."
        )
        raw, mode = llm.ask_json(system, {"text": masked})
        if not raw:
            return {}, mode
        allowed = {"level": LEVELS, "enroll": ENROLLS, "plan": PLANS}
        return {k: v for k, v in raw.items() if k in allowed and isinstance(v, str) and v in allowed[k]}, mode

    # ---- data -----------------------------------------------------------------------------------------------
    def candidates(self, today: date) -> tuple[list[RealNotice], int]:
        """Open 장학 notices (newest copy of each title) and how many were left out as closed."""
        out, seen, closed = [], set(), 0
        for notice_id, title, _ in T.titles(self.store):
            key = T.compact(title)
            if "장학" not in title or key in seen:
                continue
            seen.add(key)
            notice = self.store.get(notice_id)
            if notice is None:
                continue
            if T.is_open(notice, today):
                out.append(notice)
            else:
                closed += 1
        out.sort(key=lambda n: (n.deadline is None, n.deadline or "", n.id))
        return out, closed

    def evaluate(self, notice: RealNotice, facts: dict, checks: dict) -> Candidate:
        body = T.body(self.store, notice.id)
        cond = " ".join(T.condition_lines(body))
        cand = Candidate(notice, T.verified_label(notice.url, checks))
        level, enroll, plan = facts.get("level"), facts.get("enroll"), facts.get("plan")
        if cond:
            cand.check = [name for name, rule in _CHECKS if rule.search(cond)]
        else:
            cand.check = ["지원 자격 항목이 본문에 없음 (원문 확인)"]
        if "추천서" in body:
            cand.check.append("추천서")
        if level == "undergrad" and cond and _GRAD.search(cond) and not _UNDERGRAD.search(cond):
            cand.blocked = "대학원생 대상 공고예요"
        undergrad_ok = _UNDERGRAD.search(cond) or (_ENROLLED.search(cond) and not _GRAD.search(cond))
        if level == "undergrad" and enroll != "leave" and undergrad_ok:
            cand.confirmed.append("학부 재학생 포함")
        if enroll == "leave" and re.search(r"휴학생", cond) and not _BLOCK.search(cond):
            cand.confirmed.append("휴학생 포함")
        for line in (item.text for item in T.lines(body)):
            if not _LIMIT.search(line):
                continue
            if plan == "exchange" and _EXCHANGE.search(line):
                if _BLOCK.search(line) and cand.blocked is None:
                    cand.blocked = T.clip(line, 90)
                    continue
            if (plan == "exchange" and _ABROAD.search(line)) or (plan == "leave" and _LEAVE.search(line)):
                if plan == "leave" and _BLOCK.search(line) and cand.blocked is None:
                    cand.blocked = T.clip(line, 90)
                elif sum(c.startswith("'") for c in cand.check) < 2:
                    cand.check.append(f"'{T.clip(line, 50)}'")
            elif plan is None and _LEAVE.search(line) and "휴학 시 제한" not in cand.check:
                cand.check.append("휴학 시 제한")
        exchange_lines = [ln.text for ln in T.lines(body) if _EXCHANGE.search(ln.text) and not _LIMIT.search(ln.text)]
        cand.targets_exchange = bool(_EXCHANGE.search(notice.title)) or bool(exchange_lines)
        return cand

    def _named(self, text: str) -> tuple[str, list[int]] | None:
        """(name, notice ids) of the scholarship the question names; ids empty = not in the collected notices."""
        titles, seen = [], set()
        for notice_id, title, _ in T.titles(self.store):
            if "장학" in title and (key := T.compact(title)) not in seen:
                seen.add(key)
                titles.append((notice_id, key))
        for pattern, must_exist in ((_ATTACHED, False), (_SPACED, True)):
            for name in pattern.findall(text):
                if name in _NOT_A_NAME:
                    continue
                ids = [notice_id for notice_id, key in titles if name in key]
                if ids or not must_exist:
                    return name, ids
        return None

    def _about_one(self, ctx: FlowContext, name: str, ids: list[int]) -> FlowReply:
        ctx.state["shown"] = ids
        ctx.state.pop("focus", None)
        if ids:
            return self._when(ctx)
        text = (
            f"수집한 학교 공지의 제목에서 **{name}장학금** 공고를 찾지 못했어요. 그래서 마감일은 안내할 수 없어요.\n\n"
            '지금 신청할 수 있는 공고를 보려면 "신청 기간인 장학금 알려줘"라고 물어보세요.'
        )
        return FlowReply(text, "held", calls={"llm": "none", "tools": ["notices.store"]})

    # ---- answers --------------------------------------------------------------------------------------------
    def _held(self, why: str) -> FlowReply:
        return FlowReply(why, "held", calls={"llm": "none", "tools": ["notices.store"]})

    def _facts_with_profile(self, ctx: FlowContext, facts: dict) -> dict:
        merged = dict(facts)
        if "level" not in merged and self._profile(ctx.user_id).get("department"):
            merged["level"] = "undergrad"  # onboarding profiles are undergraduate; shown as "프로필 기준"
            merged["_level_from_profile"] = True
        return merged

    def _list(self, ctx: FlowContext, facts: dict, mode: str, updated: bool) -> FlowReply:
        if not self.store.available():
            return self._held("공지 데이터가 없어 장학 공고를 확인하지 못했어요. (필요: 공지 DB)")
        notices, closed = self.candidates(ctx.today)
        if not notices:
            ctx.state["shown"] = []
            return self._held(
                f"오늘({ctx.today.isoformat()}) 기준 마감 전인 장학 공고를 찾지 못했어요. (마감 {closed}건 제외)"
            )
        facts = self._facts_with_profile(ctx, facts)
        checks = load_verification()
        cands = [self.evaluate(n, facts, checks) for n in notices]
        shown = [c for c in cands if c.blocked is None]
        blocked = [c for c in cands if c.blocked is not None]
        ctx.state["shown"] = [c.notice.id for c in shown]

        parts = []
        about = self._about(facts)
        if updated:
            parts.append(f"{about} 기준으로 다시 봤어요.")
        if facts.get("plan") == "exchange":
            if any(c.targets_exchange for c in cands):
                hits = ", ".join(_short(c.notice.title) for c in cands if c.targets_exchange)
                parts.append(f"교환학생(파견) 관련 내용이 있는 장학 공고: {hits} (자격 확인 필요)")
            else:
                parts.append("**교환학생 대상 장학 공고는 확인되지 않았어요.**")
        parts.append(
            f"마감 전인 장학 공고 **{len(shown)}건**을 찾았어요. 자격은 공고마다 달라 모두 **자격 확인 필요**예요."
            + (f" (마감된 {closed}건 제외)" if closed else "")
        )
        sources: list[tuple[str, str]] = []
        parts += ["", "| 장학 공고 | 마감 | 확인된 조건 | 추가 확인 필요 | 신청 |", "| --- | --- | --- | --- | --- |"]
        for c in shown:
            sources.append(T.source(c.notice))
            parts.append(self._row(c, len(sources), ctx.today, facts))
        if blocked:
            parts += ["", "본문 조건상 지원이 어려워 보여 표에서 뺀 공고 (원문 확인 권장):"]
            for c in blocked:
                sources.append(T.source(c.notice))
                parts.append(f"- {_short(c.notice.title)} [{len(sources)}]: {c.blocked}")
        missing = [k for k in ("enroll", "plan") if k not in facts]
        if "level" not in facts:
            missing.insert(0, "level")
        status = "answered"
        if missing and not updated:
            status = "ask"
            ask = {
                "level": "학적(학부/대학원)",
                "enroll": "지금 재학 중인지 휴학 중인지",
                "plan": "다음 학기 계획(재학·휴학·교환학생)",
            }
            parts += ["", f"{' · '.join(ask[k] for k in missing[:2])}을 알려주시면 조건을 다시 맞춰볼게요."]
        else:
            parts += ["", "신청 전에 각 공고 원문의 지원 자격과 제출 서류를 꼭 확인하세요."]
        calls = {"llm": mode, "tools": ["notices.store", "notices.verification"]}
        return FlowReply("\n".join(parts), status, sources=sources, calls=calls)

    @staticmethod
    def _about(facts: dict) -> str:
        bits = []
        if facts.get("level"):
            bits.append(LEVELS[facts["level"]] + ("(프로필)" if facts.get("_level_from_profile") else ""))
        if facts.get("enroll"):
            bits.append(ENROLLS[facts["enroll"]])
        if facts.get("plan"):
            bits.append(PLANS[facts["plan"]])
        return " · ".join(bits) or "알려주신 정보"

    @staticmethod
    def _row(c: Candidate, n: int, today: date, facts: dict) -> str:
        due = T.when(c.notice.deadline, today)
        if c.notice.deadline and not c.notice.deadline_certain:
            due += " (추정)"
        confirmed = ", ".join(c.confirmed) or ("—" if facts.get("level") else "학적 정보 필요")
        check = ", ".join(dict.fromkeys(c.check)) or "원문 확인"
        link = f"[공지]({c.notice.url})" if T.official(c.notice.url) else "원문 링크 없음"
        cells = [f"{_short(c.notice.title)} [{n}]", f"{due} · {c.label}", confirmed, f"자격 확인 필요: {check}", link]
        return "| " + " | ".join(cell.replace("|", "/") for cell in cells) + " |"

    def _earliest(self, ctx: FlowContext) -> FlowReply:
        if not self.store.available():
            return self._held("공지 데이터가 없어 마감일을 비교하지 못했어요. (필요: 공지 DB)")
        ids = ctx.state.get("shown")
        if ids is None:
            notices = self.candidates(ctx.today)[0]
        else:
            notices = [n for n in (self.store.get(i) for i in ids) if n is not None]
        dated = [n for n in notices if n.deadline and date.fromisoformat(n.deadline) >= ctx.today]
        calls = {"llm": "none", "tools": ["notices.store", "notices.verification"]}
        if not dated:
            return FlowReply(
                f"보여드린 후보 {len(notices)}건 중 오늘 이후 마감일이 확인된 공고가 없어요.", "held", calls=calls
            )
        first = min(dated, key=lambda n: (n.deadline, n.id))
        ctx.state["focus"] = first.id
        label = T.verified_label(first.url, load_verification())
        left = (date.fromisoformat(first.deadline) - ctx.today).days
        link = f"[공지 원문]({first.url})" if T.official(first.url) else "원문 링크 없음"
        text = "\n".join(
            [
                f"앞에서 보여드린 {len(notices)}건 중 가장 먼저 마감하는 건 **{_short(first.title)}**이에요 [1].",
                "",
                f"- **마감**: {T.when(first.deadline, ctx.today)}" + ("" if first.deadline_certain else " (추정)"),
                f"- **원문**: {label}",
                f"- **신청**: {link}",
                "",
                "자격 확인 필요: 신청 전에 원문의 지원 자격을 확인하세요."
                + (" 오늘이 마감일이에요." if left == 0 else ""),
            ]
        )
        sources = [T.source(first)]
        return FlowReply(
            text, "answered", sources=sources, deadline=first.deadline if first.deadline_certain else None, calls=calls
        )

    def _when(self, ctx: FlowContext) -> FlowReply:
        """'그럼 언제까지야?': the candidate in focus (or the only one shown); otherwise the shown deadlines + which one."""
        if not self.store.available():
            return self._held("공지 데이터가 없어 마감일을 확인하지 못했어요. (필요: 공지 DB)")
        ids = list(ctx.state.get("shown") or [])
        focus = ctx.state.get("focus") if ctx.state.get("focus") in ids else (ids[0] if len(ids) == 1 else None)
        calls = {"llm": "none", "tools": ["notices.store", "notices.verification"]}
        checks = load_verification()
        if focus is not None and (notice := self.store.get(focus)) is not None:
            due = T.when(notice.deadline, ctx.today) if notice.deadline else "본문에서 마감일을 확인하지 못했어요"
            link = f"[공지 원문]({notice.url})" if T.official(notice.url) else "원문 링크 없음"
            text = "\n".join(
                [
                    f"**{_short(notice.title)}**의 마감은 **{due}**이에요 [1].",
                    "",
                    f"- **원문**: {T.verified_label(notice.url, checks)}",
                    f"- **신청**: {link}",
                ]
            )
            deadline = notice.deadline if notice.deadline and notice.deadline_certain else None
            return FlowReply(text, "answered", sources=[T.source(notice)], deadline=deadline, calls=calls)
        notices = [n for n in (self.store.get(i) for i in ids) if n is not None]
        if not notices:
            return FlowReply("앞에서 보여드린 장학 후보가 없어요. 장학금을 다시 찾아볼까요?", "held", calls=calls)
        parts = ["어느 공고의 마감이 궁금하세요? 앞에서 보여드린 후보의 마감일이에요.", ""]
        sources = []
        for n in notices:
            sources.append(T.source(n))
            due = T.when(n.deadline, ctx.today)
            parts.append(f"- {_short(n.title)} [{len(sources)}]: {due} · {T.verified_label(n.url, checks)}")
        return FlowReply("\n".join(parts), "ask", sources=sources, calls=calls)
