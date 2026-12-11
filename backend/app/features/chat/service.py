"""Real ChatService: wraps `app.agent.ask` (P1) when it exists, else streams the Fake scenarios.

The service owns chat ids and chat_logs; whatever id the upstream produces is replaced so ids are
unique and persisted. Pre-stream ApiError propagates untouched (router turns it into HTTP).
"""

import asyncio
import json
import logging
import os
from datetime import date
from typing import AsyncIterator, Callable, Protocol

from app.contracts import chat as C
from app.errors import ApiError

from .store import ChatLogStore

log = logging.getLogger("uvicorn.error.ask")  # shown in the server log next to uvicorn's own lines


class Planner(Protocol):
    def handle(self, user_id: str, conversation_key: str, text: str): ...


_ROUTER = None


def default_flows() -> list:
    """Ask Campus task flows in priority order (features/chat/flows). `CP_ASK_TIMETABLE=0` drops the timetable flow,
    `CP_ASK_FLOWS=0` drops all of them (the agent answers everything)."""
    from .flows import registry

    return registry.default_flows()


def _default_router():
    global _ROUTER
    if os.getenv("CP_ASK_FLOWS", "1") == "0":
        return None
    if _ROUTER is None:
        from .flows.router import FlowRouter

        _ROUTER = FlowRouter(default_flows())
    return _ROUTER


def _default_agent() -> Callable | None:
    try:
        from app import agent  # P1: async generator ask(user_id, session_id, question) -> ChatEvent
    except ImportError:  # pragma: no cover
        return None
    return getattr(agent, "ask", None)


class Service:
    def __init__(self, db_path: str | None = None, agent: Callable | None = None, planner: Planner | None = None):
        self._store = ChatLogStore(db_path or os.getenv("CP_DB") or ":memory:")
        self._agent = agent or _default_agent()
        # An injected agent (tests) gets no flows unless a planner (timetable) is passed too.
        if planner is not None:
            from .flows.router import FlowRouter
            from .flows.timetable import TimetableFlow

            self._router = FlowRouter([TimetableFlow(planner)])
        else:
            self._router = None if agent is not None else _default_router()

    def get_log(self, chat_id: int) -> dict | None:
        return self._store.get(chat_id)

    async def _routed(self, user_id: str, session_id: str, question: str) -> AsyncIterator[C.ChatEvent]:
        """Task-flow turns (timetable, today, notice, scholarship, club, graduation) go to their flow, off the event
        loop (solver, data reads, maybe one LLM call); everything else, a greeting included, goes to the agent."""
        routed = None
        if self._router is not None:
            routed = await asyncio.to_thread(self._router.handle, user_id, session_id, question)
            if routed is not None:  # which flow and tools ran, LLM used or not: no question text, user id or key
                name, reply = routed
                log.info("ask.flow %s", json.dumps({"status": reply.status, **reply.calls}, ensure_ascii=False))
        stream = _flow_events(routed[1]) if routed is not None else self._upstream(user_id, session_id, question)
        async for event in stream:
            yield event

    def _upstream(self, user_id: str, session_id: str, question: str) -> AsyncIterator[C.ChatEvent]:
        if self._agent is not None:
            return self._agent(user_id, session_id, question)
        from app.fakes.chat import FakeChatService  # offline fallback until P1 ships the agent

        return FakeChatService().ask(user_id, session_id, question)

    async def ask(self, user_id: str, session_id: str, question: str) -> AsyncIterator[C.ChatEvent]:
        stream = self._routed(user_id, session_id, question)
        chat_id = self._store.create(user_id, session_id, question)
        text = ""
        started = False
        try:
            async for event in stream:
                started = True
                if isinstance(event, C.DeltaEvent):
                    text += event.text
                elif isinstance(event, C.ResetEvent):
                    text = ""
                elif isinstance(event, C.DoneEvent):
                    event = event.model_copy(update={"chatId": chat_id})
                    self._store.finish(
                        chat_id,
                        text,
                        event.status,
                        [s.model_dump() for s in event.sources],
                        event.deadline,
                        event.department.model_dump() if event.department else None,
                        event.deadlineNoticeId,
                    )
                    self._mirror_for_fake_briefing(user_id, chat_id, question, event)
                elif isinstance(event, C.ErrorEvent):
                    self._store.set_status(chat_id, "error", text)
                yield event
        except ApiError:
            if not started:
                self._store.set_status(chat_id, "error")
            raise
        finally:  # closed before done/error (client left, router timeout): stored as interrupted, never finished
            self._store.interrupt(chat_id, text)

    # ---- conversation history (beta router; every call is scoped to the signed-in user) ----
    def sessions(self, user_id: str) -> list[dict]:
        return self._store.sessions(user_id)

    def session(self, user_id: str, session_id: str) -> dict:
        found = self._store.session(user_id, session_id)
        if found is None:
            raise ApiError(404, "NOT_FOUND", "대화를 찾을 수 없어요.")
        return found

    def rename_session(self, user_id: str, session_id: str, title: str) -> dict:
        title = " ".join((title or "").split())
        if not 1 <= len(title) <= 40:
            raise ApiError(422, "VALIDATION_ERROR", "대화 제목은 1~40자로 적어 주세요.")
        if not self._store.rename(user_id, session_id, title):
            raise ApiError(404, "NOT_FOUND", "대화를 찾을 수 없어요.")
        return {"sessionId": session_id, "title": title}

    def delete_session(self, user_id: str, session_id: str) -> None:
        if not self._store.delete(user_id, session_id):
            raise ApiError(404, "NOT_FOUND", "대화를 찾을 수 없어요.")

    def _mirror_for_fake_briefing(self, user_id: str, chat_id: int, question: str, done: C.DoneEvent) -> None:
        """Pin needs chat data; while briefing runs on its Fake, expose the answer to it."""
        from app.fakes import state

        state.get(user_id).chats[chat_id] = {
            "question": question,
            "sources": [s.model_dump() for s in done.sources],
            "deadline": done.deadline,
        }

    def pin_to_briefing(self, user_id: str, chat_id: int, briefing_service) -> C.ChatPinResponse:
        """Create a durable briefing pin from an owner-scoped SQLite chat log."""
        log = self._store.get(chat_id)
        if log is None or log["user_id"] != user_id or not log.get("deadline"):
            raise ApiError(404, "NOT_FOUND", "고정할 마감 정보가 없어요.")

        repo = briefing_service.repo
        notice = _cited_notice(log.get("sources") or [], log["deadline"])
        if notice is not None:  # the answer cites a real notice: pin that card (same title, deadline, source)
            repo.set_interaction(user_id, notice.briefing_id, pinned=True)
            return C.ChatPinResponse(briefingId=notice.briefing_id, isPinned=True)
        title = log["question"][:40]
        with repo._connect() as conn:  # the same answer pinned twice -> the same card, not a duplicate
            same = conn.execute(
                "SELECT n.briefing_id FROM notices n JOIN user_briefings u ON u.briefing_id = n.briefing_id "
                "WHERE u.user_id = ? AND n.title = ? AND n.deadline = ? AND n.source_url IS NULL",
                (user_id, title, log["deadline"]),
            ).fetchone()
            briefing_id = int(conn.execute("SELECT COALESCE(MAX(briefing_id), 0) + 1 FROM notices").fetchone()[0])
        if same is not None:
            repo.set_interaction(user_id, int(same[0]), pinned=True)
            return C.ChatPinResponse(briefingId=int(same[0]), isPinned=True)
        repo.insert_notice(
            briefing_id,
            title,
            "Ask Campus 답변에서 고정한 마감 정보예요.",
            date.fromisoformat(log["deadline"]),
            True,
        )
        repo.set_interaction(user_id, briefing_id, pinned=True)
        return C.ChatPinResponse(briefingId=briefing_id, isPinned=True)

    def rate(self, user_id: str, chat_id: int, rating: str) -> C.RatingResponse:
        log = self._store.get(chat_id)
        if log is None or log["user_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "대화를 찾을 수 없어요.")
        self._store.rate(chat_id, rating)
        return C.RatingResponse(chatId=chat_id, rating=rating, reviewCaseCreated=rating == "down")


def _cited_notice(sources: list[dict], deadline: str):
    """The first cited real notice whose deadline (the shared re-read rule) is the pinned one, else None."""
    from app.features.notices.repo import NoticeStore

    store = NoticeStore()
    if not store.available():
        return None
    for source in sources:
        url = source.get("url") or ""
        if url.startswith("http"):
            notice = store.by_url(url)
            if notice is not None and notice.deadline == deadline:
                return notice
    return None


_STATUS_DETAIL = {
    "timetable": "시간표 조건을 확인하고 있어요",
    "today": "오늘 일정과 마감을 확인하고 있어요",
    "notice": "공지 원문을 확인하고 있어요",
    "scholarship": "장학 공지와 자격 조건을 확인하고 있어요",
    "club": "동아리 자료를 확인하고 있어요",
    "week": "이번 주 일정과 확인된 공고를 모으고 있어요",
    "graduation": "졸업요건과 이수 내역을 확인하고 있어요",
}


async def _flow_events(reply) -> AsyncIterator[C.ChatEvent]:
    """A task-flow turn: its checked text, sources and (if any) a verified, pinnable deadline.

    "ask" (the flow needs a value) is a normal answer for the chat UI; "held" keeps its meaning.
    """
    detail = _STATUS_DETAIL.get(reply.calls.get("flow", ""), "자료를 확인하고 있어요")
    yield C.StatusEvent(stage="verifying", detail=detail)
    yield C.DeltaEvent(text=reply.text)
    status = "held" if reply.status == "held" else "answered"
    sources = [C.Source(title=title, url=url) for title, url in reply.sources]
    yield C.DoneEvent(chatId=0, status=status, sources=sources, deadline=reply.deadline)
