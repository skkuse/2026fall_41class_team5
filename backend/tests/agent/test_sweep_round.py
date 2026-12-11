"""Sweep round (2026-12-06): new phrasings run through the chat API path; each case was a wrong or missing answer."""

import asyncio

import pytest

from app.agent import ask
from app.agent.core.evidence import _topic_terms, normalize_query
from app.agent.core.session import SESSION_MEMORY
from app.contracts.chat import DeltaEvent, DoneEvent


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    monkeypatch.setenv("CP_BETA", "1")
    SESSION_MEMORY.clear()
    yield
    SESSION_MEMORY.clear()


def run(question, session="sweep"):
    async def go():
        return [e async for e in ask("demo-user", session, question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


def test_a_card_whose_summary_only_mentions_the_topic_is_not_its_deadline():
    """'교환학생 마감일' was answered with the 글로벌 버디 deadline (its summary says 교환학생과 ...)."""
    text, done = run("교환학생 마감일")
    assert "버디" not in text
    assert all("briefing" not in s.url for s in done.sources)


def test_polite_request_endings_are_not_topic_words():
    assert _topic_terms(list(normalize_query("졸업 요건 알려주세요").terms)) == ["졸업", "요건"]
    text, done = run("졸업 요건 알려주세요")
    assert done.status == "answered", text
    assert [s.url for s in done.sources] == ["https://demo.skku.edu/corpus/04_graduation"]


def test_deadline_question_answers_from_a_date_written_in_the_source():
    text, done = run("수강정정 언제까지?")
    assert done.status == "answered", text
    assert "3월 4일" in text


@pytest.mark.parametrize("question", ["국가장학금 몇일까지야", "국가장학금 며칠까지야?"])
def test_colloquial_how_many_days_is_a_deadline_question(question):
    text, done = run(question)
    assert done.status == "answered", text
    assert done.deadline


def test_slang_for_national_scholarship_gets_the_deadline_sentence():
    text, done = run("국장 언제까지 신청해?")
    assert done.status == "answered", text
    assert "까지입니다" in text


def test_thanks_is_not_answered_with_a_greeting():
    text, done = run("고마워")
    assert done.status == "answered"
    assert "반가워요" not in text


def test_asking_who_the_assistant_is_gets_an_introduction():
    text, done = run("너 누구야?")
    assert done.status == "answered"
    assert "Campus Pilot" in text


@pytest.mark.parametrize(
    ("question", "urls"),
    [
        ("졸업 요건 좀 알려줄래?", ["https://demo.skku.edu/corpus/04_graduation"]),
        ("안녕하세요 국가장학금 신청 방법 알려주세요", ["https://demo.skku.edu/corpus/02_scholarship"]),
        (
            "국가장학금이랑 기숙사 마감 알려줘",
            ["https://demo.skku.edu/corpus/02_scholarship", "https://demo.skku.edu/corpus/06_dormitory"],
        ),
        (
            "수강신청 그리고 졸업요건",
            ["https://demo.skku.edu/corpus/04_graduation", "https://demo.skku.edu/corpus/01_course_registration"],
        ),
        ("graduation requirements", ["https://demo.skku.edu/corpus/04_graduation"]),
        ("when is dorm application", ["https://demo.skku.edu/corpus/06_dormitory"]),
        ("my scholarship deadline", ["https://demo.skku.edu/corpus/02_scholarship"]),
    ],
)
def test_more_phrasings_answer_from_the_right_sources(question, urls):
    text, done = run(question)
    assert done.status == "answered", text
    assert [s.url for s in done.sources] == urls


@pytest.mark.parametrize("question", ["오늘 마감", "이번 주말까지 할 거"])
def test_short_agenda_wordings_list_this_weeks_deadlines(question):
    text, done = run(question)
    assert done.status == "answered", text
    assert "이번 주 안에 마감되는 일" in text


def test_a_deadline_question_without_the_word_마감_still_reads_the_briefing():
    text, done = run("버디 프로그램 언제까지야")
    assert done.status == "answered", text
    assert "글로벌 버디" in text


def test_a_course_name_alone_routes_to_the_timetable():
    from app.agent.agents.orchestrator import classify_intent

    assert classify_intent("대학영어 시간") == "timetable"
    text, done = run("대학영어 시간")
    assert done.status == "answered" and "GEC1002" in text


def test_alias_is_whole_word_only_and_never_widens_source_matching():
    from app.agent.core.evidence import alternatives

    assert "국가장학금" in normalize_query("국장은 언제까지?").terms
    assert "국가장학금" not in normalize_query("한국장학재단 누리집").terms
    assert "국장" not in alternatives("국가장학금")


def test_attached_랑_is_stripped_but_a_word_ending_in_랑_is_kept():
    assert "기숙사" in normalize_query("기숙사랑 장학금").terms
    assert "사랑" in normalize_query("사랑 이야기").terms
