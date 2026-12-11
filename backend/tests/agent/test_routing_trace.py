import asyncio

from app.agent import ask
from app.agent.agents.guide import classify_intent
from app.agent.core.tools import ToolRegistry
from app.agent.core.trace import TraceBuffer, question_metadata


def test_intent_classifier_routes_supported_domains():
    assert classify_intent("동아리 추천해줘") == "activity"
    assert classify_intent("이번 학기 수강 과목 찾아줘") == "timetable"
    assert classify_intent("오늘 브리핑 마감 알려줘") == "briefing"
    assert classify_intent("오늘 날씨 알려줘") == "out_of_scope"
    assert classify_intent("장학금 신청 일정") == "campus_info"


def test_registry_whitelist_rejects_unregistered_tool():
    registry = ToolRegistry(allowed_tools={"activity_recommendations"})
    registry.register("activity_recommendations", lambda user_id: user_id)
    assert registry.call("activity_recommendations", "u1") == "u1"
    try:
        registry.call("delete_everything")
    except KeyError as exc:
        assert "delete_everything" in str(exc)
    else:
        raise AssertionError("unregistered tool was callable")


def test_trace_buffer_is_sanitized_and_ring_bounded():
    buffer = TraceBuffer(enabled=True, max_items=1)
    trace = buffer.start("secret question", 123)
    trace.add("tool", tool="activity_recommendations", args={"user_id": "u1", "token": "nope"})
    buffer.finish(trace, "passed")
    data = buffer.snapshot()[0]
    assert data["question"]["length"] == len("secret question")
    assert "secret question" not in str(data)
    assert "token" not in str(data)
    assert data["verifier"] == "passed"


def test_question_metadata_is_hash_and_length_only():
    metadata = question_metadata("학생 이메일 foo@example.com")
    assert metadata["length"] > 0
    assert "foo@example.com" not in str(metadata)
    assert len(metadata["sha256"]) == 64


def test_activity_answer_uses_calling_users_personalized_tool_result(monkeypatch):
    class ActivityService:
        def recommendations(self, user_id, category, division):
            class Result:
                activities = [type("Card", (), {"name": "AI 연구 동아리" if user_id == "a" else "글로벌 버디"})()]

            return Result()

    monkeypatch.setattr("app.services.get", lambda feature: ActivityService())

    async def collect(user_id):
        return [event async for event in ask(user_id, "s", "동아리 추천해줘")]

    async def run():
        return await asyncio.gather(collect("a"), collect("b"))

    a_events, b_events = asyncio.run(run())
    assert a_events[1].text != b_events[1].text
