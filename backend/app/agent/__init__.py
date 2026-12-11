"""Public offline agent entry point used by the chat service."""

import re
from collections.abc import AsyncIterator

from app.contracts import chat as C

from .agents.common import HELD_DEPARTMENT
from .agents.guide import GuideAgent
from .agents.orchestrator import _is_beta_smalltalk as is_smalltalk
from .core.index import reindex_default as reindex
from .core.pii import strip_pii
from .core.session import SESSION_MEMORY, is_followup, rewrite, topic_label, topic_terms

_POINTS_BACK = re.compile(r"^\s*(그럼|그러면|그렇다면|그건|그거|그것|거기|그 )")
_ASKS_DEADLINE = re.compile(r"마감|언제까지|기한|며칠까지")
WHICH_DEADLINE_TEXT = '무엇의 마감인지 알려 주세요. 예: "국가장학금 신청 마감은 언제야?"'


def _day(iso: str) -> str:
    return f"{int(iso[:4])}년 {int(iso[5:7])}월 {int(iso[8:10])}일"


async def ask(user_id: str, session_id: str, question: str) -> AsyncIterator[C.ChatEvent]:
    """Yield verified F2 events; no user identity is sent to an LLM.

    A follow-up without its own topic ("마감은 언제야?") is completed with the previous turn's
    topic from the same user and session (FR-F2-12); the status line says which topic was used.
    """
    question = strip_pii(question) or question
    remembered = SESSION_MEMORY.topic(user_id, session_id)
    # A greeting is a greeting even after an answer: never rewrite it into "<previous topic> 안녕" (#54 review).
    followup = is_followup(question) and bool(remembered) and not is_smalltalk(question)
    if is_followup(question) and _ASKS_DEADLINE.search(question):
        previous = SESSION_MEMORY.deadline(user_id, session_id) if remembered else None
        if previous is not None:  # "그럼 마감은 언제야?": the deadline the previous verified answer stated
            deadline, sources = previous
            title = sources[0].title
            yield C.StatusEvent(
                stage="searching", detail=f"앞 답변({topic_label(remembered)})의 마감을 확인하고 있어요"
            )
            yield C.DeltaEvent(
                text=f"앞 답변의 「{title}」 마감은 {_day(deadline)}({deadline})이에요 [1]. 정확한 시간과 조건은 원문을 확인해 주세요."
            )
            yield C.DoneEvent(chatId=0, status="answered", sources=list(sources), deadline=deadline)
            return
        if not remembered:  # "마감은 언제야?" with nothing before it in this chat: ask what it is about
            yield C.StatusEvent(stage="searching", detail="질문 맥락을 확인하고 있어요")
            yield C.DeltaEvent(text=WHICH_DEADLINE_TEXT)
            yield C.DoneEvent(chatId=0, status="held", department=HELD_DEPARTMENT)
            return
    effective = rewrite(question, remembered) if followup else question
    # "그럼 신청 서류는?" as the first message points at an answer this chat never gave: hold, do not guess.
    missing_context = not remembered and _POINTS_BACK.match(question) is not None
    if followup:
        yield C.StatusEvent(stage="searching", detail=f"앞 질문({topic_label(remembered)})에 이어서 찾고 있어요")
    shown = ""  # the web app concatenates deltas as they come, so sentences need their own separator
    async for event in GuideAgent().ask(user_id, session_id, effective, missing_context):
        if isinstance(event, C.ResetEvent):
            shown = ""
        elif isinstance(event, C.DeltaEvent):
            if shown and not shown[-1].isspace() and event.text and not event.text[0].isspace():
                event = C.DeltaEvent(text=" " + event.text)
            shown += event.text
        if isinstance(event, C.DoneEvent) and not followup:
            if event.status == "answered" and event.sources:
                SESSION_MEMORY.remember(user_id, session_id, topic_terms(question))
                SESSION_MEMORY.remember_deadline(user_id, session_id, event.deadline, tuple(event.sources))
            elif not is_smalltalk(question):  # a greeting keeps the conversation's topic
                SESSION_MEMORY.forget(user_id, session_id)
        yield event


__all__ = ["ask", "reindex", "GuideAgent"]
