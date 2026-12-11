"""Ask Campus entry point (F2): rule answers for small talk and scope, then the orchestrated agents.

The public surface (`GuideAgent`, `classify_intent`) is unchanged; the work is split into a planning
orchestrator and four agents (curation, activity, timetable, knowledge) in this package (FR-AGT-01).
"""

from __future__ import annotations

from datetime import date

from app.contracts import chat as C
from app.features.notices import NoticeStore

from ..core.llm import LLMClient, default_llm
from ..core.pii import strip_pii
from ..core.tools import ToolRegistry
from ..core.trace import TRACE_BUFFER
from ..tools.catalog import CatalogTool, load_user_context
from ..tools.notices import NoticeSearchTool, stale_days_default
from .activity import ActivityAgent
from .common import (  # noqa: F401  (re-exported for callers and tests)
    FOLLOW_UP_TEXT,
    HELD_DEPARTMENT,
    Turn,
    _topic_terms,
)
from .curation import CurationAgent
from .knowledge import KnowledgeAgent, NoticesAgent
from .orchestrator import Orchestrator, _is_beta_smalltalk, classify_intent, plan, smalltalk_reply
from .timetable import TimetableAgent

__all__ = ["HELD_DEPARTMENT", "GuideAgent", "_is_beta_smalltalk", "_topic_terms", "classify_intent"]

ALLOWED_TOOLS = frozenset({"activity_recommendations", "course_search", "briefing_deadlines", "notice_search"})


class GuideAgent:
    def __init__(
        self,
        llm: LLMClient | None = None,
        budget_seconds: float = 30.0,
        notice_store: NoticeStore | None = None,
        today: date | None = None,
        stale_days: int | None = None,
    ):
        self.llm = llm or default_llm()
        self.budget_seconds = budget_seconds
        self.notice_store = notice_store
        self.today = today
        self.stale_days = stale_days if stale_days is not None else stale_days_default()

    def _tools(self, user_id: str, trace) -> ToolRegistry:
        registry = ToolRegistry(
            per_tool_limit=2,
            turn_budget_seconds=self.budget_seconds,
            allowed_tools=set(ALLOWED_TOOLS),
            on_call=lambda name, keys: trace.add("tool", tool=name, args=dict.fromkeys(keys)),
            on_reject=lambda name: trace.add("tool_rejected", tool=name),
            on_done=lambda name, ms: trace.add("tool_done", tool=name, duration_ms=ms),
        )

        def activity_recommendations(category: str = "all"):
            from app import services

            return services.get("activity").recommendations(user_id, category, None)

        def course_search(query: str):
            return CatalogTool().search(query, load_user_context(user_id))

        def briefing_deadlines():
            from app import services

            return services.get("briefing").today(user_id).briefings

        def notice_search(query: str):
            return NoticeSearchTool(self.notice_store, self.today).search(query)

        registry.register("activity_recommendations", activity_recommendations)
        registry.register("course_search", course_search)
        registry.register("briefing_deadlines", briefing_deadlines)
        registry.register("notice_search", notice_search)
        return registry

    def _orchestrator(self) -> Orchestrator:
        knowledge = KnowledgeAgent(self.llm, self.budget_seconds, self.notice_store, self.today, self.stale_days)
        agents = (
            CurationAgent(),
            ActivityAgent(),
            ActivityAgent(deadline_only=True),
            TimetableAgent(),
            knowledge,
            NoticesAgent(knowledge),
        )
        return Orchestrator({agent.name: agent for agent in agents})

    async def ask(self, user_id: str, session_id: str, question: str, missing_context: bool = False):
        """`missing_context`: a follow-up ("그럼 …") arrived with no earlier answer in this chat to build on."""
        buffer = TRACE_BUFFER
        trace = buffer.start(question, user_id)
        question = strip_pii(question) or question
        intent = classify_intent(question)
        trace.add("intent", intent=intent)
        chat_id = abs(hash((user_id, session_id, question))) % 900000 + 100000
        if _is_beta_smalltalk(question):  # official screens too (PAGE-REVIEW A4)
            yield C.StatusEvent(stage="searching", detail="질문 범위를 안내하고 있어요")
            yield C.DeltaEvent(text=smalltalk_reply(question))
            yield C.DoneEvent(chatId=chat_id, status="answered")
            buffer.finish(trace, "rule_based")
            return
        if intent == "out_of_scope":
            yield C.StatusEvent(stage="searching", detail="질문 범위를 확인하고 있어요")
            yield C.DeltaEvent(text="캠퍼스 생활과 관련된 질문에 답할 수 있어요. 학사·장학·활동·시간표를 물어보세요.")
            yield C.DoneEvent(chatId=chat_id, status="out_of_scope")
            buffer.finish(trace, "not_applicable")
            return
        if missing_context:
            yield C.StatusEvent(stage="searching", detail="질문 맥락을 확인하고 있어요")
            yield C.DeltaEvent(text=FOLLOW_UP_TEXT)
            yield C.DoneEvent(chatId=chat_id, status="held", department=HELD_DEPARTMENT)
            buffer.finish(trace, "held")
            return
        yield C.StatusEvent(stage="searching", detail="학교 자료를 찾고 있어요")
        turn = Turn(user_id, session_id, question, chat_id, trace, self._tools(user_id, trace), buffer, intent=intent)
        async for event in self._orchestrator().run(turn, plan(intent, question)):
            yield event
