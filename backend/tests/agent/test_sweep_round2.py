"""Sweep round 2 (2026-12-06): phrasings that were held or answered from the wrong source, via the chat API path."""

import asyncio
from datetime import datetime, timezone

import pytest

from app.agent import ask
from app.agent.agents.orchestrator import classify_intent, plan
from app.agent.core.session import SESSION_MEMORY
from app.contracts.chat import DeltaEvent, DoneEvent

_NOW = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return _NOW.astimezone(tz) if tz else _NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    from app.fakes import state
    from app.features.briefing import repo

    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_FAKE_TODAY", _NOW.date().isoformat())
    for module in (state, repo):
        monkeypatch.setattr(module, "datetime", _Frozen)
    SESSION_MEMORY.clear()
    yield
    SESSION_MEMORY.clear()


def run(question, session="sweep2"):
    async def go():
        return [e async for e in ask("demo-user", session, question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize("question", ["해커톤 마감", "해커톤 언제까지 신청해?"])
def test_an_activity_deadline_is_answered_from_the_activity_list(question):
    text, done = run(question)
    assert done.status == "answered", text
    assert "캠퍼스 해커톤" in text and "모집 마감" in text
    assert [s.url for s in done.sources] == ["synthetic"]


def test_a_category_deadline_lists_that_category():
    text, done = run("공모전 마감 언제야")
    assert done.status == "answered", text
    assert "해커톤" in text


def test_a_topic_deadline_never_lists_unrelated_activities():
    assert "activity_deadline:activity_recommendations" in [str(s) for s in plan("briefing", "해커톤 마감")]
    text, done = run("휴학 마감 언제야")
    assert done.status == "held"
    assert all(s.url != "synthetic" for s in done.sources)


@pytest.mark.parametrize("question", ["자료구조 어려워?", "자료구조 난이도"])
def test_part_of_a_course_name_with_a_course_attribute_goes_to_the_timetable(question):
    assert classify_intent(question) == "timetable"
    text, done = run(question)
    assert done.status == "answered", text
    assert "insufficient data" in text


def test_part_of_a_course_name_does_not_capture_an_activity_question():
    assert classify_intent("소프트웨어 동아리 추천") == "activity"


def test_credits_are_given_when_asked():
    text, done = run("인공지능개론 몇 학점?")
    assert done.status == "answered", text
    assert "3학점" in text


def test_credits_follow_up_keeps_the_course():
    run("인공지능개론", "credits")
    text, done = run("몇 학점?", "credits")
    assert done.status == "answered", text
    assert "인공지능개론" in text and "학점" in text


def test_this_month_lists_deadlines_until_the_month_ends():
    text, done = run("이번 달에 마감되는 거")
    assert done.status == "answered", text
    assert text.startswith("이번 달 안에 마감되는 일")
    assert "2026-12-14" in text


@pytest.mark.parametrize("question", ["내일 마감", "내일까지 해야 하는 거"])
def test_tomorrow_is_an_agenda_question(question):
    text, done = run(question)
    assert done.status == "answered", text
    assert "마감" in text


def test_academic_calendar_does_not_cite_the_graduation_source():
    text, done = run("학사 일정")
    assert done.status == "answered", text
    assert [s.url for s in done.sources] == ["https://demo.skku.edu/corpus/08_academic_calendar"]
