"""FR-F2-12: a follow-up question without its own topic reuses the previous turn's topic (same user + session)."""

import asyncio

import pytest

from app.agent import ask
from app.agent.core.session import SESSION_MEMORY, is_followup, topic_terms
from app.contracts.chat import DeltaEvent, DoneEvent, StatusEvent


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    SESSION_MEMORY.clear()
    yield
    SESSION_MEMORY.clear()


def turn(question, user="demo-user", session="s1"):
    async def run():
        return [event async for event in ask(user, session, question)]

    events = asyncio.run(run())
    done = events[-1]
    assert isinstance(done, DoneEvent), events
    text = " ".join(e.text for e in events if isinstance(e, DeltaEvent))
    details = " ".join(e.detail or "" for e in events if isinstance(e, StatusEvent))
    return text, done, details


def test_topic_terms_drop_generic_and_pointing_words():
    assert topic_terms("국가장학금 신청 방법은?") == ("국가장학금", "장학금")
    assert topic_terms("그거 서류는 뭐 필요해?") == ()
    assert topic_terms("마감은 언제야?") == ()


@pytest.mark.parametrize("question", ["마감은 언제야?", "그거 언제까지야?", "서류는?", "어디서 신청해?"])
def test_followup_detection(question):
    assert is_followup(question)


@pytest.mark.parametrize("question", ["기숙사 입사 신청은?", "오늘 날씨 알려줘", "고마워", "졸업요건이 궁금해요"])
def test_new_topics_are_not_followups(question):
    assert not is_followup(question)


def test_followup_reuses_previous_topic_and_says_so():
    turn("국가장학금 신청 방법은?")
    text, done, details = turn("어디서 신청해?")
    assert done.status == "answered", text
    assert "한국장학재단" in text
    assert "국가장학금" in details


def test_followup_deadline_question_keeps_the_topic():
    turn("기숙사 입사 신청은?")
    text, done, _ = turn("그거 언제까지야?")
    assert done.status == "answered", text
    assert "12월 20일" in text


def test_new_topic_replaces_the_previous_one():
    turn("국가장학금 신청 방법은?")
    turn("기숙사 입사 신청은?")
    text, _, _ = turn("언제까지야?")
    assert "12월 20일" in text
    assert "12월 16일" not in text


def test_context_does_not_leak_across_sessions_or_users():
    turn("국가장학금 신청 방법은?", user="u1", session="s1")
    for user, session in (("u1", "s2"), ("u2", "s1")):
        _, _, details = turn("어디서 신청해?", user=user, session=session)
        assert "국가장학금" not in details


def test_out_of_scope_turn_clears_the_topic():
    turn("국가장학금 신청 방법은?")
    turn("오늘 날씨 알려줘")
    _, _, details = turn("어디서 신청해?")
    assert "국가장학금" not in details


def test_memory_is_bounded():
    for i in range(SESSION_MEMORY.max_sessions + 10):
        SESSION_MEMORY.remember("u", f"s{i}", ("장학금",))
    assert len(SESSION_MEMORY) == SESSION_MEMORY.max_sessions
