"""Flow E: club recommendation from the 2026 club booklet + recruitment only from confirmed, open notices.

Turn 1 "인사캠에서 농구나 운동 동아리 추천해줘" -> up to 5 booklet clubs ranked by rule (club_data.search).
Follow-ups (only while this flow is active): "그중 지금 모집하는 곳 있어?" checks just the shown clubs against the
notices DB (title names the club + 모집/신입/부원, deadline >= today) and the verified-notice list; "그중 인사캠만"
narrows the shown list. The booklet never confirms recruiting (all "unknown"), so nothing is "모집 중" without a
verified open notice. The LLM (optional) may only map an unusual interest word to one of the fixed categories.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.features.notices import NoticeStore

from . import club_data as cd
from . import llm
from .base import FlowContext, FlowReply

TOOLS = ["clubs.booklet", "notices.verified"]
TOP = 5
BOOKLET = "2026 동아리 홍보책자(양 캠퍼스 동아리연합회)"
UNKNOWN = "현재 모집 여부 미확인"

_CLUB = re.compile(r"동아리|소모임|동호회|(?<!지원\s)단체|학회")
_INTENT = re.compile(
    r"추천|찾|알려|있어|있나|있을까|있는지|어디|뭐|무슨|어떤|소개|골라|들고\s*싶|하고\s*싶|들어가|가입|궁금|목록|리스트"
)
_NOT_OURS = re.compile(r"공지|동아리방|동방")
_RECRUIT = re.compile(r"모집|지원|신입|가입|들어갈\s*수|뽑")
_NARROW = re.compile(
    r"그중|그 중|이중|이 중|거기서|여기서|그 동아리|그 곳|그곳|만\s*(?:보여|알려|추려|남겨)?\s*[?.!줘]*$"
)
# other flows' topics: while active, such a turn is never a club follow-up (the router asks us first)
_OTHER_TOPIC = re.compile(
    r"장학|수강|학점|졸업|시간표|과목|강의|성적|등록금|휴학|복학|오늘|내일|이번\s*주|요일|오전|오후|빼줘"
)
_RECRUIT_WORDS = ("모집", "신입", "부원")
_LLM_SYSTEM = (
    "You map a Korean student's club interest to ONE category from `categories`. "
    'Reply JSON {"category": "<one of categories>"} or {"category": null} if none fits. Never invent categories.'
)


def _norm(s: str) -> str:
    return "".join(s.split()).casefold()


@dataclass
class Recruit:
    status: str  # "open" (verified + open) | "unverified" (open, not verified) | "closed" | "none"
    title: str = ""
    url: str = ""
    deadline: str = ""


class ClubFlow:
    name = "club"

    def __init__(
        self,
        clubs_path=None,
        store: NoticeStore | None = None,
        verification: Callable[[], dict] | None = None,
    ):
        self._clubs_path = clubs_path
        self._store = store
        self._verification = verification

    # -- routing ---------------------------------------------------------------------------------------------
    def starts(self, text: str) -> bool:
        return bool(_CLUB.search(text) and _INTENT.search(text) and not _NOT_OURS.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        started = self.starts(text)
        st = ctx.state
        if not started and not ctx.active:
            return None
        other = bool(_OTHER_TOPIC.search(text))
        has_values = bool(cd.parse_campus(text) or cd.parse_interests(text))
        recruit = bool(_RECRUIT.search(text)) and not other
        follow = ctx.active and bool(st.get("shown")) and not other and (recruit or bool(_NARROW.search(text)))
        if follow and not recruit and not has_values:
            follow = False  # "그중 제일 빠른 건?": not a club question
        if not started and not follow and (other or not has_values):
            return None  # another flow's turn or a new topic: change nothing
        data = cd.load(self._clubs_path)
        if data.error:
            st.clear()
            return _held(data)
        if follow:
            narrowed = self._narrow(data, st, text)
            if narrowed is not None:
                if recruit:
                    st["shown"] = [m.club.key for m in narrowed]
                    return self._recruiting(ctx, data)
                return narrowed_reply(self, ctx, data, narrowed, text)
            return self._recruiting(ctx, data)
        return self._recommend(ctx, data, text, started)

    # -- turn 1: recommend -----------------------------------------------------------------------------------
    def _recommend(self, ctx: FlowContext, data: cd.ClubData, text: str, started: bool) -> FlowReply:
        st = ctx.state
        keep = ctx.active or st.get("pending")
        campus = cd.parse_campus(text) or (st.get("campus") if keep else None)
        interests = cd.parse_interests(text) or (list(st.get("interests") or []) if keep else [])
        llm_mode = "none"
        if not interests and _has_field_words(text):
            interests, llm_mode = _llm_interest(text)
        st.update(campus=campus, interests=interests)
        calls = {"llm": llm_mode, "tools": list(TOOLS)}
        if not campus or not interests:
            st["pending"] = True
            return FlowReply(_ask(campus, interests), "ask", [], None, calls)
        st["pending"] = False
        matches = cd.search(data, campus, interests)
        if not matches:
            st["shown"] = st["base"] = []
            return FlowReply(_no_match(data, campus, interests), "answered", [], None, calls)
        top = matches[:TOP]
        st["shown"] = st["base"] = [m.club.key for m in top]
        st["matched_total"] = len(matches)
        return self._list_reply(ctx, top, campus, interests, len(matches), calls)

    def _list_reply(self, ctx, top, campus, interests, total, calls, lead: str | None = None) -> FlowReply:
        recruit = self._recruit_map(ctx, [m.club for m in top])
        sources: list[tuple[str, str]] = []
        lines = []
        for m in top:
            c = m.club
            cites = " ".join(f"p.{p} [{_cite(sources, *_booklet_source(p))}]" for p in c.pages)
            sns = "".join(
                f" · 공개 SNS [{_cite(sources, f'{c.name} 인스타그램 (공개 SNS, 최신성 미확인)', u)}]"
                for u in c.public_urls
            )
            r = recruit.get(c.key) or Recruit("none")
            status = f"모집 중(공지 확인, 마감 {r.deadline})" if r.status == "open" else UNKNOWN
            lines.append(
                f"- **{c.name}** ({c.campus}, {'·'.join(c.categories)}): {'; '.join(c.activities) or c.summary}"
                f" · 추천 이유: {m.reason} · 근거: 책자 {cites}{sns} · {status}"
            )
        where = "캠퍼스 구분 없이" if campus == cd.ANY_CAMPUS else f"**{campus}**에서"
        words = "·".join(i.word for i in interests)
        head = lead or (
            f"{where} '{words}' 관련 동아리 {total}곳을 찾았어요"
            + (f". 활동이 직접 맞는 곳부터 상위 {len(top)}곳이에요." if total > len(top) else ".")
        )
        body = "\n".join(lines)
        tail = (
            f"내용은 {BOOKLET} 내용을 요약한 것이고 쪽수는 책자 PDF 기준이에요. 책자에는 모집 일정이 없어서, 학교 공지로 "
            f"확인된 곳만 '모집 중'으로 표시해요. 공개 SNS는 책자에 적힌 계정이라 최신인지 확인하지 않았어요.\n\n"
            '다음: "그중 지금 모집하는 곳 있어?"라고 물으면 보여드린 곳의 모집 공지를 확인해 드려요.'
        )
        return FlowReply(f"{head}\n\n{body}\n\n{tail}", "answered", sources, None, calls)

    # -- follow-ups ------------------------------------------------------------------------------------------
    def _narrow(self, data: cd.ClubData, st: dict, text: str) -> list[cd.Match] | None:
        campus, interests = cd.parse_campus(text), cd.parse_interests(text)
        if not campus and not interests:
            return None
        base = [c for c in (data.by_key(k) for k in st.get("base") or st.get("shown") or []) if c]
        out = []
        for c in base:
            if campus and not c.on_campus(campus):
                continue
            if interests:
                ms = cd.search(cd.ClubData([c]), cd.ANY_CAMPUS, interests)
                if not ms:
                    continue
                out.append(ms[0])
            else:
                ms = cd.search(cd.ClubData([c]), cd.ANY_CAMPUS, list(st.get("interests") or []))
                out.append(ms[0] if ms else cd.Match(c, 0, "앞선 추천"))
        st["narrow_campus"] = campus
        return out

    def _recruiting(self, ctx: FlowContext, data: cd.ClubData) -> FlowReply:
        clubs = [c for c in (data.by_key(k) for k in ctx.state.get("shown") or []) if c]
        calls = {"llm": "none", "tools": list(TOOLS)}
        if not clubs:
            return FlowReply(
                "앞에서 보여드린 동아리가 없어요. 캠퍼스와 관심 분야를 알려 주세요.", "ask", [], None, calls
            )
        recruit = self._recruit_map(ctx, clubs)
        sources: list[tuple[str, str]] = []
        lines, open_deadlines = [], []
        for c in clubs:
            r = recruit.get(c.key) or Recruit("none")
            if r.status == "open":
                n = _cite(sources, r.title, r.url)
                lines.append(f"- **{c.name}**: **모집 중** — 공지 [{n}], 마감 {r.deadline}")
                open_deadlines.append(r.deadline)
            elif r.status == "unverified":
                n = _cite(sources, r.title, r.url)
                lines.append(f"- **{c.name}**: {UNKNOWN} — 관련 공지 [{n}](마감 {r.deadline})가 있지만 검증 전이에요")
            elif r.status == "closed":
                n = _cite(sources, r.title, r.url)
                lines.append(f"- **{c.name}**: {UNKNOWN} — 확인된 모집 공지 [{n}]는 {r.deadline}에 마감됐어요")
            else:
                sns = " (책자에 공개 SNS 있음)" if c.public_urls else ""
                lines.append(f"- **{c.name}**: {UNKNOWN}{sns}")
        if open_deadlines:
            head = f"보여드린 {len(clubs)}곳 중 **{len(open_deadlines)}곳**이 학교 공지로 모집 중인 게 확인됐어요."
        else:
            head = f"보여드린 {len(clubs)}곳 중 학교 공지로 지금 모집 중인 게 확인된 곳은 없어요."
        tail = (
            "다음: 미확인인 곳은 각 동아리 공개 SNS(인스타그램)나 동아리연합회 안내에서 모집 일정을 확인해 보세요. "
            "모집 여부는 학교 공지 중 동아리 이름과 모집·신입·부원이 제목에 있고 오늘 기준 마감 전이며 "
            "원문 대조가 끝난 공지만 인정해요."
        )
        deadline = min(open_deadlines) if open_deadlines else None
        return FlowReply(f"{head}\n\n" + "\n".join(lines) + f"\n\n{tail}", "answered", sources, deadline, calls)

    def _recruit_map(self, ctx: FlowContext, clubs: list[cd.Club]) -> dict[str, Recruit]:
        store = self._store or NoticeStore()
        notices = store.recent(1000) if store.available() else []
        if not notices:
            return {}
        verified = (self._verification or _load_verification)()
        today = ctx.today.isoformat()
        out: dict[str, Recruit] = {}
        for c in clubs:
            name = _norm(c.name)
            best: Recruit | None = None
            for n in notices:
                title = _norm(n.title)
                if name not in title or not any(w in title for w in _RECRUIT_WORDS) or not n.deadline:
                    continue
                if n.deadline < today:
                    cand = Recruit("closed", n.title, n.url, n.deadline)
                else:
                    rec = verified.get(n.url) or {}
                    ok = rec.get("ok") is True and str(rec.get("deadline", ""))[:10] == n.deadline
                    cand = Recruit("open" if ok else "unverified", n.title, n.url, n.deadline)
                rank = {"open": 3, "unverified": 2, "closed": 1}
                if best is None or rank[cand.status] > rank[best.status]:
                    best = cand
            if best:
                out[c.key] = best
        return out


def narrowed_reply(flow: ClubFlow, ctx, data, narrowed, text) -> FlowReply:
    st = ctx.state
    calls = {"llm": "none", "tools": list(TOOLS)}
    if not narrowed:
        return FlowReply(
            "앞서 보여드린 동아리 중에는 그 조건에 맞는 곳이 없어요. 조건을 바꿔 새로 찾아볼까요?",
            "answered",
            [],
            None,
            calls,
        )
    st["shown"] = [m.club.key for m in narrowed]
    campus = st.get("narrow_campus")
    lead = f"앞서 보여드린 곳 중 조건에 맞는 {len(narrowed)}곳이에요" + (
        f" ({campus} 기준, 양 캠퍼스 동아리 포함)." if campus and campus != cd.ANY_CAMPUS else "."
    )
    interests = list(st.get("interests") or [])
    return flow._list_reply(ctx, narrowed, st.get("campus"), interests, len(narrowed), calls, lead=lead)


def _load_verification() -> dict:
    from app.campus_life.notices import load_verification

    return load_verification()


def _booklet_source(page: int) -> tuple[str, str]:
    return f"2026 동아리 홍보책자 p.{page} (원본 비공개)", f"book:clubs-2026#p{page}"


def _cite(sources: list[tuple[str, str]], title: str, url: str) -> int:
    for i, (_, u) in enumerate(sources):
        if u == url:
            return i + 1
    sources.append((title, url))
    return len(sources)


def _has_field_words(text: str) -> bool:
    rest = re.sub(r"동아리|소모임|중앙|추천|해\s*줘|알려|찾아|있어|있나|[?.!,~]|에서|하는|좋은|재밌는", " ", text)
    for _, words in cd._CAMPUS_WORDS:
        for w in words:
            rest = rest.replace(w, " ")
    return bool(re.search(r"[가-힣A-Za-z]{2,}", rest))


def _llm_interest(text: str) -> tuple[list[cd.Interest], str]:
    if not llm.available():
        return [], "off"
    clean = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\d{6,}", " ", text)[:200]
    result, mode = llm.ask_json(_LLM_SYSTEM, {"question": clean, "categories": list(cd.CATEGORIES)})
    category = (result or {}).get("category")
    interest = cd.interest_for_category(category) if isinstance(category, str) else None
    return ([interest] if interest else []), mode


def _ask(campus: str | None, interests: list) -> str:
    fields = "운동·밴드·댄스·봉사·학술·종교 같은 분야"
    if not campus and not interests:
        return f"어느 캠퍼스(인사캠/자과캠/상관없음)에서 어떤 분야({fields}) 동아리를 찾으세요?"
    if not campus:
        return "어느 캠퍼스 동아리를 찾으세요? (인사캠 / 자과캠 / 상관없음)"
    return f"어떤 분야 동아리를 찾으세요? ({fields})"


def _no_match(data: cd.ClubData, campus: str, interests: list) -> str:
    where = "캠퍼스 구분 없이" if campus == cd.ANY_CAMPUS else f"{campus}에서"
    words = "·".join(i.word for i in interests)
    near = ", ".join(cd.nearby_categories(data, campus))
    return (
        f"{BOOKLET}에서 {where} '{words}'에 맞는 동아리를 찾지 못했어요.\n\n"
        f"- 이 캠퍼스에 동아리가 많은 분과: {near}\n"
        "- 책자에 실리지 않은 동아리가 있을 수 있어요.\n\n"
        '다음: 위 분과 중 하나로 다시 물어보세요 (예: "운동 동아리 추천해줘").'
    )


def _held(data: cd.ClubData) -> FlowReply:
    why = {"missing": "파일이 없어요", "unreadable": "파일을 읽을 수 없어요(JSON 배열이 아님)"}.get(
        data.error or "", f"올바른 레코드가 없어요(건너뛴 레코드 {data.skipped}개)"
    )
    text = (
        f"동아리 추천은 지금 답할 수 없어요: 동아리 책자 데이터 {why}.\n\n"
        "- 필요한 파일: `CP_CLUBS_JSON` 경로 또는 `private_data/clubs/clubs.json` (2026 동아리 홍보책자 정리본)\n"
        f"- 필요한 필드: {cd.REQUIRED_FIELDS}\n\n"
        "다음: 운영자에게 데이터 파일을 요청하거나, 동아리연합회 안내를 직접 확인해 주세요."
    )
    return FlowReply(text, "held", [], None, {"llm": "none", "tools": ["clubs.booklet"]})
