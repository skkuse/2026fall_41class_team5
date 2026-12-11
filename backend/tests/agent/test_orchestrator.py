"""FR-AGT-01: an orchestrator plans which agents run, in order, and hands the turn on when one cannot answer."""

import asyncio

import pytest

from app.agent.agents import guide
from app.agent.agents.common import Turn
from app.agent.agents.guide import ALLOWED_TOOLS, GuideAgent
from app.agent.agents.orchestrator import PLANS, Orchestrator, Step, plan
from app.agent.core.trace import TRACE_BUFFER
from app.contracts.chat import DeltaEvent, DoneEvent
from app.features.notices import NoticeStore


@pytest.fixture
def trace_on(monkeypatch):
    monkeypatch.setattr(TRACE_BUFFER, "enabled", True)
    TRACE_BUFFER._items.clear()
    yield
    TRACE_BUFFER._items.clear()


def run(question, tmp_path):
    agent = GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db"))

    async def go():
        return [e async for e in agent.ask("u", f"orch:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return events, TRACE_BUFFER.snapshot()[-1]


def test_every_plan_ends_with_an_agent_that_always_finishes():
    for intent, steps in PLANS.items():
        assert steps[-1].agent in {"knowledge", "timetable"}, intent
        assert all(step.tool in ALLOWED_TOOLS for step in steps)


@pytest.mark.parametrize(
    ("intent", "agents"),
    [
        ("timetable", ["timetable"]),
        ("activity", ["activity", "knowledge"]),
        ("briefing", ["curation", "knowledge"]),
        ("campus_info", ["knowledge"]),
        ("unknown", ["knowledge"]),
    ],
)
def test_plan_per_intent(intent, agents):
    assert [step.agent for step in plan(intent)] == agents


@pytest.mark.parametrize(
    ("question", "steps"),
    [
        ("이번 주에 뭐 해야 해?", ["curation:briefing_deadlines", "knowledge:notice_search"]),
        ("인공지능 수업 추천해줘", ["timetable:course_search"]),
        ("수강신청 일정 알려줘", ["knowledge:notice_search"]),
    ],
)
def test_the_plan_is_traced_before_any_tool_runs(trace_on, tmp_path, question, steps):
    _, trace = run(question, tmp_path)
    names = [e["name"] for e in trace["events"]]
    planned = next(e for e in trace["events"] if e["name"] == "plan")
    assert planned["steps"] == steps
    assert names.index("plan") < names.index("tool")


def test_unanswered_step_hands_the_turn_to_the_next_agent(trace_on, tmp_path):
    # 동아리 질문이 활동 자료와 맞지 않으면 지식 에이전트가 이어받아 답하거나 보류한다
    events, trace = run("요리 동아리 추천", tmp_path)
    handoffs = [e for e in trace["events"] if e["name"] == "handoff"]
    assert [h["agent"] for h in handoffs] == ["knowledge"]
    assert events[-1].status in {"answered", "held"}


def test_answered_step_does_not_hand_off(trace_on, tmp_path):
    events, trace = run("이번 주에 뭐 해야 해?", tmp_path)
    assert events[-1].status == "answered"
    assert not any(e["name"] == "handoff" for e in trace["events"])


def test_orchestrator_runs_steps_in_order_until_one_finishes():
    calls = []

    class Silent:
        def __init__(self, name):
            self.name = name

        async def run(self, turn):
            calls.append(self.name)
            return
            yield  # pragma: no cover - makes this an async generator

    class Answers(Silent):
        async def run(self, turn):
            calls.append(self.name)
            turn.finished = True
            yield DeltaEvent(text="ok")

    trace = TRACE_BUFFER.start("q", "u")
    turn = Turn("u", "s", "q", 1, trace, None, TRACE_BUFFER)
    orchestrator = Orchestrator({"a": Silent("a"), "b": Answers("b"), "c": Silent("c")})

    async def go():
        return [e async for e in orchestrator.run(turn, (Step("a", "t"), Step("b", "t"), Step("c", "t")))]

    assert [e.text for e in asyncio.run(go())] == ["ok"]
    assert calls == ["a", "b"]


def test_only_whitelisted_tools_are_registered():
    registry = GuideAgent()._tools("u", TRACE_BUFFER.start("q", "u"))
    assert set(registry._tools) == ALLOWED_TOOLS
    assert guide.classify_intent("오늘 날씨 알려줘") == "out_of_scope"
