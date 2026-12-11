"""Timetable design by conversation (FR-F5-02/07): ask for missing conditions, call the real generator, verify.

Stateful per (user_id, conversation_key); the chat entry point calls `TimetableChatPlanner.handle()` and gets
None when the turn is not a timetable-design turn (greetings, unrelated questions), so the normal agent answers.

Trust order (CON-005): the LLM (via `llm_conditions.interpret`) only proposes free days / credits / avoided slots;
this module's rule parser decides 학년, 교양/전공 비중, "N학점", "월요일 오전" and drops LLM values the text does
not ground. Candidates come only from `Service.generate`; every plan is re-checked here against the catalog
(sections exist, no time overlap, credits sum, free days, avoided times) before it is shown.

Generator mapping: credits -> conditions.min/maxCredits, 공강 -> conditions.freeDays, 오전/오후 ->
conditions.avoidSlots (periods from contracts/periods.json; 오전 = periods ending by 12:00), 통학/기숙사 ->
residence. Not expressible in TimetableRequest, so handled here: 교양/전공 비중 (returned plans are re-ranked
by 교양 credit share and the reply says so) and 학년 (recorded only; the generator uses the profile's admission
year for recommended courses).
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from app.contracts import periods
from app.contracts import timetable as T
from app.contracts.common import Slot
from app.errors import ApiError

from . import catalog_source, llm, review_prefs, slots
from . import service as tt_service
from .llm_conditions import interpret
from .models import Course
from .ranking import is_general_education
from .verifier import verify_plan

Focus = Literal["교양", "전공", "균형"]
Status = Literal["ask", "answered", "held"]
_DAYS = ("MON", "TUE", "WED", "THU", "FRI")
_KO = dict(zip(_DAYS, "월화수목금", strict=True))
_FROM_KO = {v: k for k, v in _KO.items()}
_START = re.compile(
    r"시간표.*(짜|설계|만들|추천|구성|다시)|(짜|설계|만들|추천|구성).*시간표"
    r"|(공강|학점|전공\s*필수|교양|팀플).{0,40}짜\s*(줘|주세요|봐|줄래)"
)
_FIX_REQUIRED = re.compile(r"전공\s*필수.{0,10}(고정|넣|포함|꼭|유지|빼지)")
_CONDITION_WORDS = (
    "학년", "교양", "전공", "학점", "요일", "욜", "공강", "오전", "오후", "점심", "교시", "빼", "피해", "비워", "비우", "통학", "기숙사",
)  # fmt: skip
_GREETING = re.compile(r"^\s*(안녕|하이|ㅎㅇ|hi|hello|고마워|고맙|감사|땡큐|thanks|ㄱㅅ|좋아|오케이|ok|ㅇㅋ)", re.I)
_FOCUS_QUALIFIERS = ("위주", "중심", "많이", "우선", "비중", "주로", "로 채", "만 ")
_REMOVE_FREE = ("취소", "말고", "없어도", "안 해도", "풀어", "빼고")
_CLEAR_AVOID = re.compile(r"피할\s*시간.*(비워|취소|없애|풀어|빼)|(오전|오후).*(취소|다시\s*넣|풀어|괜찮)")
_TOD_WINDOW = 6  # chars after a weekday mention that may carry 오전/오후
_GE_WORDS = ("교양", "DS기반", "DS심화", *("성균인성", "고전", "창의", "소통", "글로벌", "인간/문화", "사회/역사"))
_MAX_SHOWN = 3


# A change to a timetable ("월요일 오전도 빼줘", "금요일 공강으로") with no timetable in this conversation.
_ORPHAN_CHANGE = re.compile(
    r"[월화수목금]요일.*(?:오전|오후|공강|빼|제외)|(?:오전|오후)\s*(?:수업)?\s*(?:도|은|는)?\s*빼"
)
_ORPHAN_TEXT = (
    "이 대화에는 아직 시간표 조건이 없어요. 새 대화는 이전 대화의 조건을 이어받지 않아요. "
    "시간표를 짜려면 학년, 교양/전공 비중, 목표 학점을 함께 알려 주세요. (예: 2학년, 교양 위주, 15학점, 금요일 공강)"
)


class Generator(Protocol):
    def generate(
        self, user_id: str, req: T.TimetableRequest, *, prefer_general: bool = False
    ) -> T.TimetableResponse: ...


@dataclass(frozen=True)
class ChatPlanState:
    """Conditions gathered so far in one conversation. Only fields the user mentions are overwritten."""

    active: bool = False
    year: int | None = None
    focus: Focus | None = None
    min_credits: float | None = None
    max_credits: float | None = None
    free_days: tuple[str, ...] = ()
    avoid_slots: tuple[tuple[str, int, int], ...] = ()  # (day, startPeriod, endPeriod)
    residence: Literal["commute", "dorm"] | None = None
    awaiting: str | None = None  # "residence" after the generator asked for it
    last_codes: tuple[str, ...] = ()  # best shown plan, for "what changed"
    required: tuple[tuple[str, str], ...] = ()  # (code, name) every plan must include (graduation hand-off)
    fix_required: bool = False  # "전공필수는 고정": untaken major-required courses open this term are kept
    review_phrases: tuple[str, ...] = ()  # "팀플 부담이 적으면" ... passed to the generator's rule parser


@dataclass(frozen=True)
class CourseLine:
    name: str
    code: str
    section: str
    credits: float
    category: str
    kind: Literal["교양", "전공"]
    slots: tuple[tuple[str, int, int], ...]  # (day, start minute, end minute) from the catalog
    reviews: int | None = None  # same-section review count (None = none linked)


@dataclass(frozen=True)
class PlanCandidate:
    timetable_id: int
    total_credits: float
    ge_credits: float
    ge_share: float
    courses: tuple[CourseLine, ...]
    checks: dict[str, bool]


@dataclass(frozen=True)
class PlanReply:
    text: str
    status: Status
    plans: list[PlanCandidate] = field(default_factory=list)
    sources: list[tuple[str, str]] = field(default_factory=list)
    calls: dict = field(default_factory=dict)


@dataclass(frozen=True)
class _Delta:
    year: int | None = None
    focus: Focus | None = None
    credits: tuple[str, float, float | None] | None = None  # ("exact"|"min"|"max"|"range", a, b)
    free_add: tuple[str, ...] = ()
    free_remove: tuple[str, ...] = ()
    free_clear: bool = False
    avoid_clear: bool = False
    avoid_add: tuple[tuple[str, int, int], ...] = ()
    residence: Literal["commute", "dorm"] | None = None
    fix_required: bool = False
    review: tuple[str, ...] = ()

    def empty(self) -> bool:
        return self == _Delta()


# ---------- parsing (rules) ----------


def _period_range(morning: bool) -> tuple[int, int]:
    rows = periods.table()["periods"]
    noon = 12 * 60
    keep = [r["period"] for r in rows if (_hm(r["end"]) <= noon if morning else _hm(r["start"]) >= noon)]
    return min(keep), max(keep)


def _hm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _day_mentions(text: str) -> list[tuple[str, int]]:
    """(day, end index of the mention): '금요일', or a bare '금' right before 공강/오전/오후."""
    found = [(_FROM_KO[m.group(1)], m.end()) for m in re.finditer(r"([월화수목금])(?:요일|욜)", text)]
    found += [(_FROM_KO[m.group(1)], m.end(1)) for m in re.finditer(r"([월화수목금])\s*(?=공강|오전|오후)", text)]
    return sorted(set(found), key=lambda x: x[1])


def _credits(text: str) -> tuple[str, float, float | None] | None:
    span = re.search(r"(\d{1,2}(?:\.\d)?)\s*[~\-]\s*(\d{1,2}(?:\.\d)?)\s*학점", text)
    if span:
        lo, hi = sorted((float(span.group(1)), float(span.group(2))))
        return ("range", lo, hi) if 0 < lo and hi <= 24 else None
    one = re.search(r"(\d{1,2}(?:\.\d)?)\s*학점", text)
    if not one or not 0 < float(one.group(1)) <= 24:
        return None
    rest = text[one.end() : one.end() + 6]
    kind = "min" if re.search(r"이상|최소", rest + text[: one.start()]) else "exact"
    kind = "max" if re.search(r"이하|최대|까지", rest) else kind
    return kind, float(one.group(1)), None


def _focus(text: str) -> Focus | None:
    if any(w in text for w in ("반반", "골고루", "균형")):
        return "균형"
    padded = text + " "
    ge, major = "교양" in text, "전공" in text
    if not any(q in padded for q in _FOCUS_QUALIFIERS):
        return None
    if ge and not major:
        return "교양"
    if major and not ge:
        return "전공"
    if ge and major:  # "전공보다 교양 위주" -> the word closest before the qualifier wins
        q = min(padded.find(q) for q in _FOCUS_QUALIFIERS if q in padded)
        return "교양" if 0 <= padded.rfind("교양", 0, q) > padded.rfind("전공", 0, q) else "전공"
    return None


def _rule_delta(text: str) -> _Delta:
    year = re.search(r"([1-6])\s*학년", text)
    if _CLEAR_AVOID.search(text):
        return _Delta(avoid_clear=True)
    free_add: list[str] = []
    avoid: list[tuple[str, int, int]] = []
    tod_days: set[str] = set()
    remove = "공강" in text and any(w in text for w in _REMOVE_FREE)
    for day, end in _day_mentions(text):
        after = text[end : end + _TOD_WINDOW]
        if "오전" in after or "오후" in after:
            tod_days.add(day)
            avoid.append((day, *_period_range("오전" in after)))
        elif "공강" in text or any(w in text for w in ("쉬", "빼", "비워", "비우", "비울", "없이")):
            free_add.append(day)
    if not tod_days and any(w in text for w in ("빼", "싫", "피해", "없이", "안 ")):
        for word, morning in (("오전", True), ("오후", False)):
            if word in text and not _day_mentions(text):
                avoid += [(d, *_period_range(morning)) for d in _DAYS]
    residence = "commute" if "통학" in text else "dorm" if "기숙사" in text else None
    review = tuple(m.group(0) for pref in review_prefs.PREFS if (m := pref.rule.search(text)))
    return _Delta(
        fix_required=bool(_FIX_REQUIRED.search(text)),
        review=review,
        year=int(year.group(1)) if year else None,
        focus=_focus(text),
        credits=_credits(text),
        free_add=() if remove else tuple(dict.fromkeys(free_add)),
        free_remove=tuple(dict.fromkeys(free_add)) if remove else (),
        free_clear=remove and not free_add,
        avoid_add=tuple(dict.fromkeys(avoid)),
        residence=residence,
    )


def _with_llm(delta: _Delta, text: str) -> tuple[_Delta, str]:
    """Add what the verified LLM/rule interpretation grounded and the rules above missed."""
    reading = interpret(text)
    # "llm": the class API read the text (and code verified it); otherwise rules, with why the LLM was not used.
    mode = "llm" if reading.used_llm else ("rule:llm_failed" if llm.available() else "rule:llm_off")
    if delta.avoid_clear or delta.free_clear:
        return delta, mode
    parsed = reading.conditions
    tod_days = {d for d, _s, _e in delta.avoid_add}
    patch: dict = {}
    if not delta.free_remove:
        extra = [d for d in parsed.freeDays if d not in tod_days and _KO[d] in text and d not in delta.free_add]
        if extra:
            patch["free_add"] = (*delta.free_add, *extra)
    slots_text = [
        (s.day, s.startPeriod, s.endPeriod) for s in parsed.avoidSlots if _KO[s.day] in text or not _day_mentions(text)
    ]
    extra_slots = [s for s in slots_text if s not in delta.avoid_add]
    if extra_slots:
        patch["avoid_add"] = (*delta.avoid_add, *extra_slots)
    if delta.credits is None and (parsed.minCredits is not None or parsed.maxCredits is not None):
        lo, hi = parsed.minCredits, parsed.maxCredits
        patch["credits"] = (
            ("range", lo, hi) if lo is not None and hi is not None else ("min", lo, None) if lo is not None
            else ("max", hi, None)
        )  # fmt: skip
    return (replace(delta, **patch) if patch else delta), mode


def _apply(st: ChatPlanState, d: _Delta) -> ChatPlanState:
    lo, hi = st.min_credits, st.max_credits
    if d.credits:
        kind, a, b = d.credits
        if kind == "exact":
            lo = hi = a
        elif kind == "range":
            lo, hi = a, b
        elif kind == "min":
            lo, hi = a, (hi if hi is not None and hi >= a else None)
        else:
            lo, hi = (lo if lo is not None and lo <= a else None), a
    free = tuple(x for x in dict.fromkeys((*st.free_days, *d.free_add)) if x not in d.free_remove)
    free = () if d.free_clear else free
    avoid = () if d.avoid_clear else tuple(dict.fromkeys((*st.avoid_slots, *d.avoid_add)))
    return replace(
        st,
        active=True,
        year=d.year if d.year is not None else st.year,
        focus=d.focus or st.focus,
        min_credits=lo,
        max_credits=hi,
        free_days=tuple(x for x in _DAYS if x in free),
        avoid_slots=avoid,
        residence=d.residence or st.residence,
        awaiting=None if d.residence else st.awaiting,
        fix_required=d.fix_required or st.fix_required,
        review_phrases=tuple(dict.fromkeys((*st.review_phrases, *d.review))),
    )


# ---------- wording ----------


def _fmt(x: float) -> str:
    return f"{x:g}"


def _credits_label(st: ChatPlanState) -> str | None:
    lo, hi = st.min_credits, st.max_credits
    if lo is not None and lo == hi:
        return f"{_fmt(lo)}학점"
    if lo is not None and hi is not None:
        return f"{_fmt(lo)}~{_fmt(hi)}학점"
    if lo is not None:
        return f"{_fmt(lo)}학점 이상"
    return f"{_fmt(hi)}학점 이하" if hi is not None else None


def _slot_label(day: str, start: int, end: int) -> str:
    morning, afternoon = _period_range(True), _period_range(False)
    when = "오전" if (start, end) == morning else "오후" if (start, end) == afternoon else f"{start}~{end}교시"
    return f"{_KO[day]}요일 {when}"


def _summary(st: ChatPlanState) -> str:
    parts = [
        f"{st.year}학년" if st.year else None,
        *(f"{name}({code}) 필수 포함" for code, name in st.required),
        "전공필수 고정" if st.fix_required else None,
        *(f"{pref.label} 선호" for pref in review_prefs.PREFS if any(pref.rule.search(x) for x in st.review_phrases)),
        f"{st.focus} 위주" if st.focus in ("교양", "전공") else "교양·전공 균형" if st.focus else None,
        _credits_label(st),
        f"{'·'.join(_KO[d] for d in st.free_days)}요일 공강" if st.free_days else None,
        *(f"{_slot_label(*s)} 제외" for s in st.avoid_slots),
    ]
    return " · ".join(p for p in parts if p)


def _changes(before: ChatPlanState, after: ChatPlanState) -> list[str]:
    out = []
    if before.year != after.year:
        out.append(f"{after.year}학년")
    if before.focus != after.focus:
        out.append(f"{after.focus} 위주")
    if (before.min_credits, before.max_credits) != (after.min_credits, after.max_credits):
        out.append(_credits_label(after) or "학점")
    added = [d for d in after.free_days if d not in before.free_days]
    gone = [d for d in before.free_days if d not in after.free_days]
    out += [f"{_KO[d]}요일 공강 추가" for d in added] + [f"{_KO[d]}요일 공강 해제" for d in gone]
    out += [f"{_slot_label(*s)} 제외 추가" for s in after.avoid_slots if s not in before.avoid_slots]
    out += [f"{_slot_label(*s)} 제외 해제" for s in before.avoid_slots if s not in after.avoid_slots]
    return out


def _ro(word: str) -> str:
    """Korean 로/으로 after a word (으로 after a final consonant other than ㄹ)."""
    last = word[-1:] or "가"
    code = ord(last) - 0xAC00
    jong = code % 28 if 0 <= code < 11172 else 0
    return f"{word}{'으로' if jong not in (0, 8) else '로'}"


def _ask(st: ChatPlanState) -> str:
    if st == replace(ChatPlanState(), active=True):
        return (
            "시간표를 같이 짜 볼게요. 학년, 교양/전공 중 어느 쪽 위주인지, 목표 학점, 빼고 싶은 요일·시간을 "
            "알려 주세요. (예: 2학년, 교양 위주, 15학점, 금요일 공강)"
        )
    missing = [
        *(["교양/전공 비중(예: 교양 위주)"] if st.focus is None else []),
        *(["목표 학점(예: 15학점)"] if st.min_credits is None and st.max_credits is None else []),
    ]
    extra = "" if (st.free_days or st.avoid_slots) else " 빼고 싶은 요일·시간이 있으면 같이 알려 주세요."
    year = "" if st.year else " 학년도 알려 주시면 기록해 둘게요."
    return f"{_ro(_summary(st))} 기억할게요. {' · '.join(missing)}을 알려 주세요.{extra}{year}"


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


# ---------- verification ----------


def _is_ge(code: str, category: str) -> bool:
    return is_general_education(code) or code.startswith("DAS") or any(w in category for w in _GE_WORDS)


def _verify(plan: T.TimetablePlan, index: dict[str, Course], st: ChatPlanState) -> PlanCandidate:
    found = [index.get(c.courseId) for c in plan.courses]
    in_catalog = all(
        f is not None and f.code == c.courseCode and f.section == c.section and f.credits == c.credits
        for f, c in zip(found, plan.courses, strict=True)
    )
    real = [f for f in found if f is not None]
    blocks = {f.course_id: slots.blocks(f) for f in real}
    avoid = [(d, *slots.interval(s, e)) for d, s, e in st.avoid_slots]
    total = sum(c.credits for c in plan.courses)
    lo = st.min_credits if st.min_credits is not None else 0
    hi = st.max_credits if st.max_credits is not None else 24
    checks = {
        "inCatalog": in_catalog,
        "noConflict": in_catalog and "overlap between courses" not in verify_plan(real).errors,
        "noDuplicate": in_catalog and "duplicate course" not in verify_plan(real).errors,
        "creditsSum": total == plan.totalCredits and lo <= total <= hi,
        "freeDays": all(d not in st.free_days for b in blocks.values() for d, _s, _e in b),
        "required": {code for code, _ in st.required} <= {c.courseCode for c in plan.courses},
        "avoidSlots": not any(
            d == ad and s < ae and a < e for b in blocks.values() for d, s, e in b for ad, a, ae in avoid
        ),
    }
    lines = tuple(
        CourseLine(
            name=c.courseName, code=c.courseCode, section=c.section, credits=c.credits, category=c.category,
            kind="교양" if _is_ge(c.courseCode, c.category) else "전공",
            slots=tuple(blocks.get(c.courseId, ())),
            reviews=c.reviewSummary.reviewCount if c.reviewSummary else None,
        )
        for c in plan.courses
    )  # fmt: skip
    ge = sum(line.credits for line in lines if line.kind == "교양")
    return PlanCandidate(plan.timetableId, total, ge, ge / total if total else 0.0, lines, checks)


def _rank(plans: list[PlanCandidate], focus: Focus | None) -> list[PlanCandidate]:
    if focus == "교양":
        return sorted(plans, key=lambda p: -p.ge_share)
    if focus == "전공":
        return sorted(plans, key=lambda p: p.ge_share)
    if focus == "균형":
        return sorted(plans, key=lambda p: abs(p.ge_share - 0.5))
    return plans


# ---------- planner ----------


class TimetableChatPlanner:
    """In-process, bounded (LRU) conversation store + the deterministic dialogue policy."""

    def __init__(
        self,
        service: Generator | None = None,
        semester: str = tt_service.SEMESTER,
        max_conversations: int = 500,
        allow_demo: bool = False,
    ):
        self._service = service or tt_service.Service()
        self._semester = semester
        self._max = max_conversations
        self._allow_demo = allow_demo  # False: no real catalog -> "held" instead of synthetic demo plans
        self._store: OrderedDict[tuple[str, str], ChatPlanState] = OrderedDict()
        self._last: dict[tuple[str, str], PlanCandidate] = {}  # best plan shown last, per conversation
        self._lock = threading.Lock()

    def last_plan(self, user_id: str, conversation_key: str) -> PlanCandidate | None:
        """The 1안 of the latest answer in this conversation (None after an ask/held turn)."""
        with self._lock:
            return self._last.get((user_id, conversation_key))

    def __len__(self) -> int:
        return len(self._store)

    def state(self, user_id: str, conversation_key: str) -> ChatPlanState:
        with self._lock:
            return self._store.get((user_id, conversation_key), ChatPlanState())

    def _put(self, key: tuple[str, str], st: ChatPlanState) -> None:
        with self._lock:
            self._store[key] = st
            self._store.move_to_end(key)
            while len(self._store) > self._max:
                gone, _ = self._store.popitem(last=False)
                self._last.pop(gone, None)

    def prime(self, user_id: str, conversation_key: str, *, required: tuple[tuple[str, str], ...] = ()) -> None:
        """Start a timetable conversation from another flow (graduation: "그 과목은 꼭 넣고 …"): the next turn's
        conditions are read as usual, and every plan must include `required` (code, name)."""
        key = (user_id, conversation_key)
        self._put(key, replace(self.state(user_id, conversation_key), active=True, required=tuple(required)))

    def handle(self, user_id: str, conversation_key: str, text: str) -> PlanReply | None:
        """None = not a timetable-design turn (let the normal agent answer). Never mutates state in that case."""
        key = (user_id, conversation_key)
        before = self.state(user_id, conversation_key)
        text = (text or "").strip()
        start = bool(_START.search(text))
        has_words = any(w in text for w in _CONDITION_WORDS)
        if not text or (_GREETING.match(text) and not has_words and not start):
            return None
        if not start and not before.active and _ORPHAN_CHANGE.search(text):
            # "월요일 오전도 빼줘" in a new conversation: earlier conditions never carry over, so ask what to build.
            return PlanReply(_ORPHAN_TEXT, "ask", calls={"intent": "timetable_design", "generator": {"ran": False}})
        if not start and not (before.active and has_words):
            return None
        if start and re.search(r"새로|처음부터", text):
            before = ChatPlanState()
        delta, mode = _with_llm(_rule_delta(text), text)
        if delta.empty() and not start:
            return None
        st = _apply(before, delta)
        calls = {
            "intent": "timetable_design",
            "conditions": {"mode": mode, "ok": True},
            "generator": {"ran": False, "status": "skipped", "plans": 0},
            "verifier": {"checked": 0, "passed": 0},
        }
        if st.focus is None or (st.min_credits is None and st.max_credits is None):
            self._put(key, st)
            return PlanReply(_ask(st), "ask", calls=calls, sources=[("규칙: 대화형 시간표 조건", "rules:chat-plan")])
        reply, st = self._generate(user_id, before, st, calls)
        self._put(key, st)
        with self._lock:
            if reply.plans:
                self._last[key] = reply.plans[0]
            else:
                self._last.pop(key, None)
        return reply

    def _open_required(self, user_id: str, st: ChatPlanState) -> set[str]:
        """Untaken major-required courses (graduation rule - transcript) that are open in this term's catalog."""
        from . import graduation

        profile = tt_service._profile(user_id)
        department = profile.get("department") or "소프트웨어학과"
        rule = tt_service.student_rule(user_id, department, profile.get("admissionYear"))
        if rule is None or not hasattr(self._service, "_pool"):
            return set()
        done = {row["courseCode"] for row in tt_service._completed(user_id)}
        offered = {c.code for c in self._service._pool(department, self._semester)[0]}
        return {code for code in graduation.missing_required(rule, done) if code in offered}

    def _request(self, st: ChatPlanState) -> T.TimetableRequest:
        return T.TimetableRequest(
            semester=self._semester,
            # conditions are already structured; only review-preference phrases ("팀플 부담 적게") go as text so the
            # generator's own rule parser reads them (CON-005: a preference counts only when the text names it)
            request=" ".join(st.review_phrases)[:500],
            conditions=T.Conditions(
                minCredits=st.min_credits,
                maxCredits=st.max_credits,
                freeDays=list(st.free_days),  # type: ignore[arg-type]
                avoidSlots=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in st.avoid_slots],  # type: ignore[arg-type]
            ),
            residence=st.residence,
        )

    def _generate(
        self, user_id: str, before: ChatPlanState, st: ChatPlanState, calls: dict
    ) -> tuple[PlanReply, ChatPlanState]:
        rules = ("규칙: 시간표 생성기(CP-SAT/DFS)", "rules:timetable-solver")
        if not catalog_source.available() and not self._allow_demo:
            calls["generator"] = {"ran": False, "status": "skipped:catalog_missing", "plans": 0}
            text = (
                f"{_summary(st)} 조건은 기억해 둘게요. 다만 강의 카탈로그가 없어 실제 개설 강의 후보를 만들 수 없어요. "
                "필요한 데이터: 학기 강의 카탈로그 DB(private_data/catalog.db 또는 CP_CATALOG_DB)."
            )
            return PlanReply(text, "held", calls=calls, sources=[rules]), st
        try:
            codes = {code for code, _ in st.required} | (self._open_required(user_id, st) if st.fix_required else set())
            extra = {"required_codes": frozenset(codes)} if codes else {}
            res = self._service.generate(user_id, self._request(st), prefer_general=st.focus == "교양", **extra)
        except ApiError as exc:
            calls["generator"] = {"ran": True, "status": f"error:{exc.code}", "plans": 0}
            return self._error(exc, st, calls, rules)
        source = _source(res.parsedConditions.notes)
        sources = [
            ("강의 카탈로그", source),
            rules,
            ("규칙: 후보 재검증(겹침·학점·카탈로그)", "rules:chat-plan-verifier"),
        ]
        if res.status != "ok" or not res.plans:
            calls["generator"] = {"ran": True, "status": "infeasible", "plans": 0}
            return PlanReply(_infeasible(st, res), "answered", calls=calls, sources=sources), st
        index = {c.course_id: c for c in self._pool(user_id)}
        checked = [_verify(p, index, st) for p in res.plans]
        good = _rank([p for p in checked if all(p.checks.values())], st.focus)[:_MAX_SHOWN]
        calls["generator"] = {"ran": True, "status": "ok", "plans": len(res.plans)}
        calls["verifier"] = {"checked": len(checked), "passed": len(good)}
        if not good:
            text = "생성기가 후보를 줬지만 코드 검증(겹침·학점·카탈로그·조건)을 통과한 안이 없어 보여 드리지 않아요."
            return PlanReply(text, "held", calls=calls, sources=sources), st
        text = _answer(before, st, good, res.parsedConditions.notes, source)
        return PlanReply(text, "answered", good, sources, calls), replace(st, last_codes=_codes(good[0]))

    def _pool(self, user_id: str) -> list[Course]:
        department = tt_service._profile(user_id).get("department") or "소프트웨어학과"
        courses, _source, _notes = tt_service.Service()._pool(department, self._semester)
        return courses

    def _error(
        self, exc: ApiError, st: ChatPlanState, calls: dict, rules: tuple[str, str]
    ) -> tuple[PlanReply, ChatPlanState]:
        if exc.code == "VALIDATION_ERROR" and any(f.field == "residence" for f in exc.fields or []):
            text = f"{_summary(st)} 조건으로 바로 만들게요. 통학인지 기숙사인지만 알려 주세요."
            return PlanReply(text, "ask", calls=calls, sources=[rules]), replace(st, awaiting="residence")
        if exc.code == "COMPLETED_COURSES_REQUIRED":
            text = (
                "이수 내역이 없어 이미 들은 과목을 거를 수 없어서 후보를 보류했어요. "
                "필요한 데이터: 이수 내역(성적표/GLS 이수 과목) 등록 후 다시 요청해 주세요."
            )
        elif exc.code == "GRADUATION_RULE_NOT_FOUND":
            text = f"졸업요건 규칙이 없어 후보를 만들 수 없어요. {exc.message} 필요한 데이터: 학과 졸업요건 규칙."
        else:
            text = f"시간표 생성기가 지금 응답하지 못했어요({exc.code}). 조건은 기억해 뒀으니 잠시 후 다시 말해 주세요."
        return PlanReply(text, "held", calls=calls, sources=[rules]), st


def _codes(plan: PlanCandidate) -> tuple[str, ...]:
    return tuple(f"{c.code}-{c.section}" for c in plan.courses)


def _source(notes: list[str]) -> str:
    found = next((m.group(1) for n in notes if (m := re.search(r"\(source: ([^;)]+)", n))), None)
    return found or catalog_source.source_label()


_REQUIRED_WHY = re.compile(r"required course (\S+): (.+?)(?: \(sections on ([A-Z,]+)\))?$")


def _required_conflict(st: ChatPlanState, detail: str) -> str | None:
    m = _REQUIRED_WHY.match(detail)
    if not m:
        return None
    code, why, days = m.group(1), m.group(2), m.group(3)
    name = dict(st.required).get(code, code)
    label = f"{name}({code})"
    if "not offered" in why:
        return f"{label}은 이번 기준 학기 카탈로그에 개설 분반이 없어요."
    if "already completed" in why:
        return f"{label}은 이미 이수한 과목이에요."
    if "prerequisites" in why:
        return f"{label}의 선수과목을 아직 이수하지 않아 넣을 수 없어요."
    when = "·".join(_KO.get(d, d) for d in (days or "").split(",") if d)
    return f"{label}의 모든 분반이 {when}요일에 있어 비우려는 요일·시간과 겹쳐요."


def _infeasible(st: ChatPlanState, res: T.TimetableResponse) -> str:
    failure = res.failure
    required = [x for c in (failure.conflicts if failure else []) if (x := _required_conflict(st, c.detail))]
    if required:
        free = "·".join(_KO[d] for d in st.free_days)
        options = [f"{free}요일 공강을 풀기" if free else None, "필수 과목을 빼거나 다른 과목으로 바꾸기"]
        return (
            f"{_summary(st)} 조건을 모두 지키는 후보가 없어요.\n"
            + "\n".join(f"- {r}" for r in required)
            + "\n어떤 조건을 바꿀까요? "
            + " / ".join(o for o in options if o)
        )
    why = " ".join(c.detail for c in failure.conflicts) if failure else ""
    tips = " / ".join(s.text for s in failure.suggestions) if failure else ""
    head = f"{_summary(st)} 조건을 모두 지키는 후보가 없어요."
    return " ".join(x for x in (head, why, f"제안: {tips}" if tips else "조건 하나를 풀어 다시 말해 주세요.") if x)


def _basis(src: str, notes: list[str]) -> str:
    """The term the candidates come from, first, so the screen and the talk never blur it."""
    if src == catalog_source.SYNTHETIC_SOURCE:
        return "기준 학기: 데모 카탈로그 (실제 개설 강좌 아님)"
    term = next((n.split("predicted-from", 1)[1].strip(" :)") for n in notes if "predicted-from" in n), "")
    return f"기준 학기: {term or '2026-2'}학기 개설 강좌 (실제 카탈로그 {src})"


def _answer(before: ChatPlanState, st: ChatPlanState, plans: list[PlanCandidate], notes: list[str], src: str) -> str:
    best = plans[0]
    pct = round(best.ge_share * 100)
    lines = [f"{_basis(src, notes)}\n{_summary(st)} 조건으로 실제 개설 강의 후보 {len(plans)}개를 찾았어요."]
    changed = _changes(before, st)
    if before.last_codes and (changed or set(_codes(best)) != set(before.last_codes)):
        new, old = set(_codes(best)), set(before.last_codes)
        moved = [f"{label} {', '.join(sorted(xs))}" for label, xs in (("빠짐", old - new), ("추가", new - old)) if xs]
        moved = moved or ["과목 구성은 그대로"]
        lines.append(f"바뀐 조건: {', '.join(changed) or '없음'} · 바뀐 과목: {' / '.join(moved)}")
    for i, plan in enumerate(plans, 1):
        lines.append(
            f"{i}안 · {_fmt(plan.total_credits)}학점 · 교양 {_fmt(plan.ge_credits)}학점({round(plan.ge_share * 100)}%)"
        )
        for c in plan.courses:
            when = ", ".join(f"{_KO[d]} {_clock(s)}-{_clock(e)}" for d, s, e in c.slots)
            review = f"후기 {c.reviews}개" if c.reviews else "후기 미확보"
            lines.append(f"- {c.name} ({c.code}-{c.section}) · {when} · {_fmt(c.credits)}학점 · {c.kind} · {review}")
    kept = [f"{'·'.join(_KO[d] for d in st.free_days)}요일 비어 있음"] if st.free_days else []
    kept += [f"{_slot_label(*s)} 비어 있음" for s in st.avoid_slots]
    lines.append(
        "코드 검증: 시간 겹침 없음 · 학점 합 일치 · 모든 분반 카탈로그 확인" + "".join(f" · {k}" for k in kept)
    )
    reason = {
        "교양": f"교양 비중이 {pct}%로 후보 중 가장 높아요",
        "전공": f"전공 비중이 {100 - pct}%로 후보 중 가장 높아요",
        "균형": f"교양 {pct}% · 전공 {100 - pct}%로 가장 고르게 섞였어요",
    }[st.focus or "균형"]
    keep = f", {'·'.join(_KO[d] for d in st.free_days)}요일 공강을 지켰어요" if st.free_days else ""
    lines.append(f"1안 추천 이유: {reason}{keep}.")
    if st.focus == "교양" and best.ge_share < 0.5:
        lines.append(
            "다만 생성기가 전공·졸업요건 과목을 우선 채워서 교양을 절반 이상으로 올린 후보는 없었어요. "
            "교양을 더 넣고 싶으면 학점을 줄이거나 다른 조건을 알려 주세요."
        )
    lines.append(
        "참고: 교양 위주는 생성기가 교양 학점에 가중치를 주고, 후보를 교양 비중 순으로 다시 정렬한 결과예요"
        + (f"; {st.year}학년은 기록만 하고 추천 과목은 프로필 입학연도 기준이에요." if st.year else ".")
    )
    if src == catalog_source.SYNTHETIC_SOURCE:
        lines.append("실제 강의 카탈로그가 없어 데모 데이터로 만든 예시예요. (source: synthetic)")
    elif any("predicted-from" in n for n in notes):
        lines.append("다음 학기 개설 데이터가 아직 없어 2026-2 카탈로그로 예상한 후보예요.")
    if any("transcript: missing" in n for n in notes):
        lines.append("이수 내역이 없어 이미 들은 과목이 섞일 수 있어요. 이수 내역을 등록하면 더 정확해요.")
    ids = ",".join(str(p.timetable_id) for p in plans)
    lines.append(
        f"[자동설계에서 비교](/timetable?plans={ids}) · 같은 후보를 시간표로 펼쳐 강의평 근거를 보고 한 과목씩 바꿀 수 있어요."
    )
    return "\n".join(lines)
