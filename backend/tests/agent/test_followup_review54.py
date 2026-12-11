"""#54 review: a greeting after an answer is a greeting; "그럼 마감은 언제야?" answers the previous answer's deadline;
an unclear deadline question in a new chat asks what it is about."""

import asyncio

import pytest

from app.agent import ask
from app.agent.core.session import SESSION_MEMORY
from app.contracts.chat import DeltaEvent, DoneEvent


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    SESSION_MEMORY.clear()
    yield
    SESSION_MEMORY.clear()


def turn(question, session="s1"):
    async def run():
        return [event async for event in ask("demo-user", session, question)]

    events = asyncio.run(run())
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize("beta", ["1", "0"])
def test_greeting_after_an_answer_is_a_greeting(monkeypatch, beta):
    monkeypatch.setenv("CP_BETA", beta)
    turn("기숙사 입사 신청은?")
    text, done = turn("안녕")
    assert isinstance(done, DoneEvent) and done.status == "answered" and "반가워" in text
    assert "기숙사" not in text


def test_deadline_followup_answers_the_previous_answers_deadline():
    first, done1 = turn("기숙사 입사 신청은?")
    assert done1.deadline, first
    text, done = turn("그럼 마감은 언제야?")
    assert done.status == "answered" and done.deadline == done1.deadline
    assert f"{int(done1.deadline[5:7])}월 {int(done1.deadline[8:10])}일" in text
    assert text != first and done.sources == done1.sources


@pytest.mark.parametrize("question", ["그럼 마감은 언제야?", "마감은 언제야?"])
def test_unclear_deadline_in_a_new_chat_asks_which_one(question):
    text, done = turn(question, session="fresh")
    assert done.status == "held" and "무엇의 마감" in text
