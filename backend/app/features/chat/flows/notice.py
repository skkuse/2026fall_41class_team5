"""Flow B: a notice -> its deadline and how to apply ("학과진입 신청은 어떻게 해?" -> "그럼 언제까지고, 어디서 해?").

The notice is found by a confident title match on the question's topic words; nothing found -> None (the general
agent answers). The headline date is `RealNotice.deadline` (the one deadline rule shared by home, chat and pins);
신청 대상 / 기간 / 방법 lines are quoted from the body by rules (`notice_text`). A follow-up reuses the notice kept
in `ctx.state` (no re-search), so both turns show the same date.
"""

from __future__ import annotations

import re

from app.campus_life.notices import load_verification
from app.fakes.state import today as clock_today
from app.features.notices.repo import NoticeStore, RealNotice

from . import notice_text as T
from .base import FlowContext, FlowReply

_ASK = re.compile(r"신청|공지|언제|방법|어떻게|마감|어디서|어디|기간|일정|모집|접수|절차")
_FOLLOW = re.compile(r"언제|마감|끝나|까지|어디|방법|어떻게|링크|기간|일정|절차|경로")
# other flows own these topics; the general agent answers chit-chat
_OTHER = re.compile(r"장학|시간표|동아리|오늘|졸업\s*요건|졸업까지|강의\s*추천|수업\s*추천|과목\s*추천")
_PARTICLE = re.compile(r"(?:은요|는요|이요|에서|으로|이랑|까지|부터|은|는|이|가|을|를|에|의|도|만|로|과|와|랑|요)$")
_STOP = {
    "신청", "공지", "언제", "방법", "어떻게", "마감", "어디서", "어디", "기간", "일정", "모집", "접수", "절차",
    "안내", "그럼", "그러면", "그리고", "언제까지", "끝나", "끝나요", "하나요", "해야", "해야돼", "해요", "하면",
    "하는", "알려줘", "알려", "주세요", "뭐야", "있어", "있나", "있나요", "어떻게해", "제일", "가장", "빨리",
    "그중", "이번", "다음", "학기", "학생", "신청은", "신청해", "해줘", "궁금해", "돼", "되나요", "나요",
    "학년도", "관련", "대한", "정보", "좀", "혹시", "어떤", "무엇", "뭐", "할까", "하지", "하죠", "신청하는",
}  # fmt: skip
_STOP_PREFIX = ("신청", "언제", "어디", "마감", "그럼", "그러", "끝나", "어떻게", "알려", "궁금", "기간", "방법")
_GENERIC = 8  # a word found in more titles than this is not a topic ("안내", "2027학년도")


def topic_words(text: str) -> list[str]:
    out = []
    for raw in re.findall(r"[가-힣A-Za-z]+", text or ""):
        word = _PARTICLE.sub("", raw) if len(raw) > 2 else raw
        if len(word) >= 2 and word not in _STOP and raw not in _STOP and not word.startswith(_STOP_PREFIX):
            out.append(word)
    return out


class NoticeFlow:
    name = "notice"

    def __init__(self, store: NoticeStore | None = None):
        self._store = store

    @property
    def store(self) -> NoticeStore:
        return self._store or NoticeStore()

    # ---- matching -------------------------------------------------------------------------------------------
    def match(self, text: str) -> int | None:
        """Id of the newest notice whose title holds the most topic words (generic words ignored); else None."""
        if not _ASK.search(text or "") or _OTHER.search(text or ""):
            return None
        words = topic_words(text)
        if not words:
            return None
        rows = T.titles(self.store)
        compact = [(i, T.compact(title)) for i, title, _ in rows]
        useful = [w for w in words if 0 < sum(w in t for _, t in compact) <= _GENERIC]
        if not useful:
            return None
        scored = [(sum(w in title for w in useful), notice_id) for notice_id, title in compact]
        top = max(score for score, _ in scored)
        if top == 0:
            return None
        tied = [notice_id for score, notice_id in scored if score == top]  # newest first
        if len(tied) > 1:  # prefer one still open today
            for notice_id in tied:
                notice = self.store.get(notice_id)
                if notice and notice.deadline and notice.deadline >= clock_today().isoformat():
                    return notice_id
        return tied[0]

    def starts(self, text: str) -> bool:
        return self.match(text) is not None

    # ---- turns ----------------------------------------------------------------------------------------------
    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        found = self.match(text)
        kept = ctx.state.get("notice_id")
        if found is not None and found != kept:
            return self._first(ctx, found)
        if kept is not None and (ctx.active or found == kept) and _FOLLOW.search(text) and not _OTHER.search(text):
            if found == kept or not self._new_topic(text, kept):
                return self._follow(ctx, kept)
        if found is not None:
            return self._first(ctx, found)
        return None

    def _new_topic(self, text: str, kept: int) -> bool:
        """The text names a topic the kept notice's title does not hold ("교환학생 모집 언제야?" after 학과진입)."""
        notice = self._load(kept)
        title = T.compact(notice.title) if notice else ""
        return any(word not in title for word in topic_words(text))

    def _load(self, notice_id: int) -> RealNotice | None:
        return self.store.get(notice_id) if self.store.available() else None

    def _held(self, why: str) -> FlowReply:
        return FlowReply(why, "held", calls={"llm": "none", "tools": ["notices.store"]})

    def _first(self, ctx: FlowContext, notice_id: int) -> FlowReply:
        notice = self._load(notice_id)
        if notice is None:
            return self._held("공지 데이터를 불러오지 못해 답할 수 없어요. (필요: 공지 DB)")
        ctx.state.clear()
        ctx.state["notice_id"] = notice.id
        body = T.body(self.store, notice.id)
        label = T.verified_label(notice.url, load_verification())
        targets, periods, methods = T.targets(body), T.periods(body, 2), T.methods(body)
        head = f"**{notice.title}** 공지 기준으로, {self._due(notice, ctx)} [1]."
        parts = [head, ""]
        parts.append(f"- **신청 대상**: {targets[0] if targets else '본문에서 대상 항목을 찾지 못했어요'}")
        if periods:
            parts += [f"- **신청 기간**: {periods[0]}"] + [f"- {p}" for p in periods[1:]]
        else:
            parts.append("- **신청 기간**: 본문에서 기간 항목을 찾지 못했어요")
        parts.append(f"- **신청 방법**: {methods[0] if methods else '본문에서 방법 항목을 찾지 못했어요'}")
        parts += ["", self._source_line(notice, label)]
        return self._reply(notice, parts, ctx.today.isoformat())

    def _follow(self, ctx: FlowContext, notice_id: int) -> FlowReply:
        notice = self._load(notice_id)
        if notice is None:
            return self._held("앞에서 본 공지를 다시 불러오지 못했어요. (필요: 공지 DB)")
        body = T.body(self.store, notice.id)
        label = T.verified_label(notice.url, load_verification())
        periods, methods = T.periods(body, 2), T.methods(body)
        head = f"앞의 **{notice.title}** 기준, {self._due(notice, ctx)} [1]."
        parts = [head, ""]
        parts.append(f"- **신청 경로**: {methods[0] if methods else '본문에서 신청 경로를 찾지 못했어요'}")
        parts += [f"- {p}" for p in periods]
        parts += ["", self._source_line(notice, label)]
        return self._reply(notice, parts, ctx.today.isoformat())

    @staticmethod
    def _due(notice: RealNotice, ctx: FlowContext) -> str:
        if not notice.deadline:
            return "본문에서 마감일을 확인하지 못했어요"
        when = T.when(notice.deadline, ctx.today).split(" · ")[0]
        if notice.deadline < ctx.today.isoformat():
            return f"신청은 **{when}에 이미 마감**됐어요"
        return f"신청 마감은 **{T.when(notice.deadline, ctx.today)}**이에요"

    @staticmethod
    def _source_line(notice: RealNotice, label: str) -> str:
        link = f"[원문 보기]({notice.url})" if T.official(notice.url) else "원문 링크 없음"
        return f"출처: [1] {notice.title} · {label} · {link}"

    @staticmethod
    def _reply(notice: RealNotice, parts: list[str], today=None) -> FlowReply:
        sources = [T.source(notice)]
        return FlowReply(
            "\n".join(parts),
            "answered",
            sources=sources,
            deadline=notice.deadline
            if notice.deadline_certain and (today is None or notice.deadline >= today)
            else None,
            calls={"llm": "none", "tools": ["notices.store", "notices.verification"]},
        )
