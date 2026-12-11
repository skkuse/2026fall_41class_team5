"""The three recommended questions on the chat screen must each answer with a source (issue #4)."""

import asyncio

import pytest

from app.agent import ask
from app.contracts.chat import DeltaEvent, DoneEvent

RECOMMENDED = ["수강신청 일정 알려줘", "국가장학금 신청 방법은?", "졸업요건이 궁금해요"]


def run(question: str):
    async def go():
        return [event async for event in ask("demo-user", "s-rec", question)]

    return asyncio.run(go())


@pytest.mark.parametrize("question", RECOMMENDED)
def test_recommended_question_answers_with_a_source(question, monkeypatch):
    monkeypatch.delenv("CP_BETA", raising=False)
    events = run(question)
    done = events[-1]
    assert isinstance(done, DoneEvent) and done.status == "answered"
    assert done.sources and done.sources[0].url
    assert "".join(e.text for e in events if isinstance(e, DeltaEvent)).strip()


def test_scholarship_question_cites_the_scholarship_note_first():
    done = run("국가장학금 신청 방법은?")[-1]
    assert "장학금" in done.sources[0].title


def test_graduation_note_is_found_despite_spacing():
    done = run("졸업요건이 궁금해요")[-1]
    assert done.status == "answered" and "graduation" in done.sources[0].url


def test_held_reasons_are_told_apart():
    nothing = run("학생식당 오늘 메뉴 알려줘")
    text = "".join(e.text for e in nothing if isinstance(e, DeltaEvent))
    assert nothing[-1].status == "held" and "찾지 못해" in text
    club = run("양자컴퓨팅 동아리 모집 공고 있어?")
    text = "".join(e.text for e in club if isinstance(e, DeltaEvent))
    assert club[-1].status == "held" and "동아리" in text


def test_follow_up_without_context_is_held_with_a_reason():
    events = run("그럼 신청 서류는 뭐가 필요해?")
    text = "".join(e.text for e in events if isinstance(e, DeltaEvent))
    assert events[-1].status == "held" and "앞 답변" in text and not events[-1].sources
