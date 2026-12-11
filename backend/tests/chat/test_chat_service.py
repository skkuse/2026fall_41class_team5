"""Real ChatService: wraps app.agent.ask when present, else the Fake; persists chat_logs."""

import asyncio

import pytest

from app.contracts import chat as C
from app.errors import ApiError
from app.fakes.chat import FakeChatService
from app.features.briefing.service import Service as BriefingService
from app.features.chat.service import Service


def run(svc, q, user="u"):
    async def go():
        return [e async for e in svc.ask(user, "s1", q)]

    return asyncio.run(go())


@pytest.fixture
def svc(tmp_path):
    """Service pinned to the scripted Fake upstream, independent of whether app.agent is importable."""
    return Service(db_path=str(tmp_path / "c.db"), agent=FakeChatService().ask)


def test_fake_upstream_is_logged(svc):
    events = run(svc, "장학금 신청은?")
    done = events[-1]
    assert isinstance(done, C.DoneEvent) and done.status == "answered" and done.deadline
    log = svc.get_log(done.chatId)
    assert log["user_id"] == "u" and log["question"] == "장학금 신청은?" and "[1]" in log["answer"]
    assert log["status"] == "answered" and log["rating"] is None


def test_agent_used_when_available(tmp_path):
    async def agent(user_id, session_id, question):
        yield C.DeltaEvent(text="안녕하세요 [1].")
        yield C.DoneEvent(chatId=0, status="answered", sources=[C.Source(title="t", url="https://x.y")])

    svc = Service(db_path=str(tmp_path / "a.db"), agent=agent)
    events = run(svc, "hi")
    assert isinstance(events[-1], C.DoneEvent) and events[-1].chatId > 0
    assert svc.get_log(events[-1].chatId)["answer"] == "안녕하세요 [1]."


def test_reset_clears_logged_answer(svc):
    done = run(svc, "리셋 테스트")[-1]
    assert "[9]" not in svc.get_log(done.chatId)["answer"]


def test_error_event_is_logged(svc):
    events = run(svc, "오류 테스트")
    assert isinstance(events[-1], C.ErrorEvent)


def test_prestream_error_propagates(svc):
    with pytest.raises(ApiError) as e:
        run(svc, "503 테스트")
    assert e.value.status == 503


def test_rating_scoped_to_owner(svc):
    chat_id = run(svc, "수강신청", user="a")[-1].chatId
    r = svc.rate("a", chat_id, "down")
    assert r.reviewCaseCreated and svc.get_log(chat_id)["rating"] == "down"
    assert not svc.rate("a", chat_id, "up").reviewCaseCreated
    with pytest.raises(ApiError) as e:
        svc.rate("b", chat_id, "up")
    assert e.value.status == 404


def test_pin_resolves_durable_chat_after_restart(tmp_path):
    db = str(tmp_path / "shared.db")
    first = Service(db_path=db, agent=FakeChatService().ask)
    chat_id = run(first, "장학금 신청은?", user="a")[-1].chatId
    first._store.conn.close()

    # A fresh chat service must be enough to resolve the chat; no fake mirror/state is involved.
    second = Service(db_path=db, agent=FakeChatService().ask)
    result = second.pin_to_briefing("a", chat_id, BriefingService())
    assert result.isPinned is True
    assert result.briefingId > 0
    assert BriefingService().repo.notice(result.briefingId) is not None
    with pytest.raises(ApiError) as error:
        second.pin_to_briefing("b", chat_id, BriefingService())
    assert error.value.status == 404


def test_pinning_the_same_answer_twice_reuses_one_card(tmp_path):
    svc = Service(db_path=str(tmp_path / "twice.db"), agent=FakeChatService().ask)
    chat_id = run(svc, "장학금 신청은?", user="a")[-1].chatId
    first = svc.pin_to_briefing("a", chat_id, BriefingService())
    again = svc.pin_to_briefing("a", chat_id, BriefingService())
    assert first.briefingId == again.briefingId


def test_no_pii_columns(svc):
    run(svc, "수강신청")
    cols = {r[1] for r in svc._store.conn.execute("PRAGMA table_info(chat_logs)")}
    assert not cols & {"name", "student_id", "email", "token"}


def test_default_upstream_is_app_agent_ask(tmp_path):
    from app import agent

    assert Service(db_path=str(tmp_path / "d.db"))._agent is agent.ask


def test_real_agent_contract_invariants(tmp_path):
    """Real offline agent: only contract invariants, so P1 can improve answers without breaking this."""
    from app import agent

    svc = Service(db_path=str(tmp_path / "r.db"), agent=agent.ask)
    events = run(svc, "수강신청은 어떻게 하나요?")
    terminal = [e for e in events if isinstance(e, (C.DoneEvent, C.ErrorEvent))]
    assert len(terminal) == 1 and events[-1] is terminal[0]
    assert all(isinstance(e, (C.StatusEvent, C.DeltaEvent, C.ResetEvent)) for e in events[:-1])
    if isinstance(terminal[0], C.DoneEvent):
        done = terminal[0]
        log = svc.get_log(done.chatId)
        assert log and log["user_id"] == "u" and log["status"] == done.status
        if done.status == "held":
            assert done.department is not None
    else:
        assert svc.get_log(1)["status"] == "error"


# --- Ask Campus timetable design conversation (features/timetable/chat_plan.py) -------------------------------------


class _Planner:
    """Stands in for TimetableChatPlanner: claims only timetable turns, remembers turns per conversation."""

    def __init__(self):
        self.seen: list[tuple[str, str, str]] = []

    def handle(self, user_id, conversation_key, text):
        from app.features.timetable.chat_plan import PlanReply

        if "시간표" not in text and not any(k == conversation_key for _, k, _ in self.seen):
            return None
        if text == "안녕":
            return None
        self.seen.append((user_id, conversation_key, text))
        return PlanReply("후보 1: 15학점 [1]", "answered", sources=[("강의 카탈로그", "real:everytime_2026-2")])


def _with_planner(tmp_path):
    async def agent(user_id, session_id, question):
        yield C.DeltaEvent(text="안녕하세요!")
        yield C.DoneEvent(chatId=0, status="answered")

    planner = _Planner()
    return Service(db_path=str(tmp_path / "p.db"), agent=agent, planner=planner), planner


def test_timetable_turns_go_to_the_planner_and_are_logged(tmp_path):
    svc, planner = _with_planner(tmp_path)
    events = run(svc, "나 오늘 시간표 짜야 돼")
    done = events[-1]
    assert isinstance(done, C.DoneEvent) and done.status == "answered" and done.chatId > 0
    assert done.sources[0].url == "real:everytime_2026-2"
    assert svc.get_log(done.chatId)["answer"].startswith("후보 1")
    assert planner.seen == [("u", "s1", "나 오늘 시간표 짜야 돼")]


def test_greeting_inside_a_timetable_conversation_reaches_the_agent(tmp_path):
    svc, _ = _with_planner(tmp_path)
    run(svc, "나 오늘 시간표 짜야 돼")
    events = run(svc, "안녕")
    assert "".join(e.text for e in events if isinstance(e, C.DeltaEvent)) == "안녕하세요!"


def test_planner_ask_status_is_shown_as_an_answer(tmp_path):
    class Asking(_Planner):
        def handle(self, user_id, conversation_key, text):
            from app.features.timetable.chat_plan import PlanReply

            return PlanReply("몇 학년이고, 몇 학점을 들을까요?", "ask")

    async def agent(user_id, session_id, question):  # pragma: no cover - not reached
        yield C.DoneEvent(chatId=0, status="answered")

    svc = Service(db_path=str(tmp_path / "q.db"), agent=agent, planner=Asking())
    done = run(svc, "나 오늘 시간표 짜야 돼")[-1]
    assert done.status == "answered" and done.sources == []


def test_failed_llm_reading_is_said_on_screen(tmp_path):
    class Failed(_Planner):
        def handle(self, user_id, conversation_key, text):
            from app.features.timetable.chat_plan import PlanReply

            return PlanReply("후보 1", "answered", calls={"conditions": {"mode": "rule:llm_failed", "ok": True}})

    async def agent(user_id, session_id, question):  # pragma: no cover - not reached
        yield C.DoneEvent(chatId=0, status="answered")

    svc = Service(db_path=str(tmp_path / "f.db"), agent=agent, planner=Failed())
    text = "".join(e.text for e in run(svc, "시간표 짜줘") if isinstance(e, C.DeltaEvent))
    assert "AI 조건 해석 호출이 실패해" in text
