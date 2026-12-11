"""Shared policy for the Ask Campus agents: hold text, topic matching, verification, and the per-turn context."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from app.contracts import chat as C

from ..core.evidence import (  # noqa: F401  (re-exported)
    _generic_terms,
    _is_generic,
    _stem,
    _topic_terms,
    alternatives,
)
from ..core.evidence import _load_config as _load_evidence_config
from ..core.index import CORPUS_META, CorpusMeta
from ..core.tools import ToolRegistry
from ..core.trace import Trace, TraceBuffer
from ..core.verifier import SourceText, Verifier
from ..tools.notices import ScoredNotice

# Synthetic corpus sources are labelled and use a non-web `demo:` id so the UI never shows a
# real-looking school address for them (#5). Corpus metadata lives with the knowledge index.
NoticeRecord = CorpusMeta
NOTICE_DB = CORPUS_META
_SEMANTIC_NOTE = "※ 질문과 단어가 정확히 겹치는 자료가 없어, 의미가 가장 가까운 자료로 안내해요."

# Unverified phone numbers are not shown; the held answer points to the official site instead (#5).
HELD_DEPARTMENT = C.Department(
    name="해당 업무 담당 부서",
    contact="성균관대학교 홈페이지(www.skku.edu)의 부서 안내에서 연락처를 확인해 주세요",
)
# Held reasons are told apart (#4, team PR #45): no matching source, no club notice, or a draft that failed checks.
_HELD_TEXT = "질문과 맞는 공식 자료를 찾지 못해 답변을 보류해요. 담당 부서에 문의해 주세요."
_ACTIVITY_HELD_TEXT = "확인된 동아리 모집 공고 자료가 아직 없어 답변을 보류해요. 담당 부서에 문의해 주세요."
UNVERIFIED_TEXT = "찾은 자료만으로는 답변 내용을 확인하지 못해 보류해요. 담당 부서에 문의해 주세요."
FOLLOW_UP_TEXT = "앞 답변을 이어받는 질문은 아직 맥락을 확인하지 못해요. 궁금한 내용을 처음부터 다시 적어 주세요."

# "What should I do this week?" asks for the upcoming deadlines, not a topic search (#4).
_AGENDA_TERMS = (
    "이번 주",
    "이번주",
    "다음 주",
    "다음주",
    "뭐 해야",
    "뭘 해야",
    "할 일",
    "할일",
    "오늘 뭐",
    "오늘 마감",
    "곧 마감",
    "주말",
    "이번 달",
    "이번달",
    "내일",
)
_AGENDA_DAYS = 7
# Words of an agenda question itself; any other topic word ("교환학생 가려면 뭐 해야 해?") makes it a topic question.
_AGENDA_WORDS = frozenset(
    "이번 이번주 다음 다음주 오늘 주 주에 주말 곧 할 할일 일 해야 해야해 해야돼 뭐 뭘 마감 마감되 마감되는 마감인 거 것 있어 돼 되는 달 달에 이번달 내일 하는 까지".split()
)


def agenda_window(question: str) -> str:
    """Which stretch an agenda question asks about: tomorrow, this month, next week or this week."""
    if "내일" in question:
        return "tomorrow"
    if "이번 달" in question or "이번달" in question:
        return "month"
    return "next_week" if is_next_week(question) else "week"


def is_next_week(question: str) -> bool:
    return "다음 주" in question or "다음주" in question


def _is_agenda_question(question: str) -> bool:
    if not any(term in question for term in _AGENDA_TERMS):
        return False
    from ..core.evidence import normalize_query

    terms = [t.casefold() for t in normalize_query(question).terms]
    return not _topic_terms([t for t in terms if not _is_generic(t, _AGENDA_WORDS)])


def _asks_deadline(question: str) -> bool:
    return any(term in question for term in ("마감", "언제까지", "기한", "몇일까지", "며칠까지"))


def _verified(trace, sources: list[SourceText], lines: list[dict[str, object]]):
    """Run the Verifier and record its outcome and error codes in the trace (FR-AGT-10, NFR-REL-04)."""
    result = Verifier(sources).verify(lines)
    trace.add("verify", ok=result.ok, errors=sorted({e.code for e in result.errors}))
    return result


def _topic_key(title: str) -> str:
    """Title without notice tags, years, terms and rounds: "[변경] 2026학년도 2학기 국가장학금 2차 신청 안내" -> "국가장학금신청"."""
    title = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", title)
    title = re.sub(r"\d+\s*(학년도|학기|차|년|월)?|안내|공지|재공지|변경|정정", "", title)
    return re.sub(r"[^0-9a-z가-힣]", "", title.casefold())


def _same_topic(a: str, b: str) -> bool:
    ka, kb = _topic_key(a), _topic_key(b)
    grams_a = {ka[i : i + 2] for i in range(len(ka) - 1)}
    grams_b = {kb[i : i + 2] for i in range(len(kb) - 1)}
    if not grams_a or not grams_b:
        return False
    return len(grams_a & grams_b) / len(grams_a | grams_b) >= 0.6


def _change_lines(hits: list[ScoredNotice]) -> list[dict[str, object]]:
    """FR-F2-05: when the two cited notices share a topic but their deadlines differ, say so explicitly.

    Citation numbers follow `_notice_answer` (hit order, starting at 1); every date is copied from its source.
    """
    if len(hits) < 2:
        return []
    first, second = hits[0].notice, hits[1].notice
    if not (first.deadline and second.deadline) or first.deadline == second.deadline:
        return []
    if not _same_topic(first.title, second.title):
        return []
    (new_i, new), (old_i, old) = sorted(((1, first), (2, second)), key=lambda p: p[1].posted_at, reverse=True)
    return [
        {"text": "같은 주제의 이전 공지와 마감일이 달라졌어요. 최신 공지를 기준으로 확인하세요.", "citations": []},
        {"text": f"최신 공지(게시일 {new.posted_at})의 마감일: {new.deadline} [{new_i}].", "citations": [new_i]},
        {"text": f"이전 공지(게시일 {old.posted_at})의 마감일: {old.deadline} [{old_i}].", "citations": [old_i]},
    ]


def _semantic_threshold(embedder_name: str) -> float:
    """Minimum cosine similarity for meaning-based recall, per embedder family (config/agent/evidence.yaml)."""
    config = (_load_evidence_config().get("semantic_min_similarity") or {}) if embedder_name else {}
    family = "openai" if embedder_name.startswith("openai:") else embedder_name
    return float(config.get(family, 1.01))  # unknown embedder: never accept


@dataclass
class Turn:
    """One question being answered: who asks, the tools allowed for this turn, and its trace.

    An agent that answers (or definitively holds) calls `finish`; an agent that cannot answer returns without
    finishing and the orchestrator hands the turn to the next step of the plan.
    """

    user_id: str
    session_id: str
    question: str
    chat_id: int
    trace: Trace
    registry: ToolRegistry
    buffer: TraceBuffer
    started: float = field(default_factory=time.monotonic)
    finished: bool = False
    notices_checked: bool = False
    partial_note: str | None = None
    intent: str = "campus_info"

    def finish(self, verifier: str) -> None:
        self.finished = True
        self.buffer.finish(self.trace, verifier)

    def answer(self, source: SourceText, text: str, extra: list[C.Source] | None = None) -> list[C.ChatEvent] | None:
        """One verified line citing one source, or None when the Verifier rejects it."""
        verified = _verified(self.trace, [source], [{"text": text, "citations": [1]}])
        if not verified.ok:
            return None
        self.finish("passed")
        sources = [C.Source(title=source.title, url=source.url), *(extra or [])]
        return [
            C.DeltaEvent(text=verified.lines[0].text),
            C.DoneEvent(chatId=self.chat_id, status="answered", sources=sources),
        ]

    def no_source_text(self) -> str:
        return _ACTIVITY_HELD_TEXT if self.intent == "activity" else _HELD_TEXT

    def held(self, text: str = _HELD_TEXT, **done: object) -> list[C.ChatEvent]:
        self.finish("held")
        return [C.DeltaEvent(text=text), C.DoneEvent(chatId=self.chat_id, status="held", **done)]
