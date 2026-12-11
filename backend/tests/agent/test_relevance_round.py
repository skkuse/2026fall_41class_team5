"""Answers must come from a source about the asked topic, not from a shared generic word (신청, 기간, 시간표)."""

import asyncio

import pytest

from app.agent.agents.guide import GuideAgent, classify_intent
from app.agent.tools.catalog import CatalogTool
from app.contracts.chat import DeltaEvent, DoneEvent
from app.features.notices import NoticeStore


def run(question, tmp_path):
    agent = GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db"))

    async def go():
        return [e async for e in agent.ask("u", f"relevance:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize("question", ["휴학 신청은 어떻게 해?", "복수전공 신청", "계절학기 수강신청 언제야?"])
def test_topics_missing_from_the_corpus_are_held(question, tmp_path):
    text, done = run(question, tmp_path)
    assert done.status == "held", text
    assert done.sources == []


def test_unrelated_source_sharing_only_generic_words_is_not_cited(tmp_path):
    _, done = run("국가장학금 신청 기간이 언제야?", tmp_path)
    assert done.status == "answered"
    assert [s.url for s in done.sources] == ["https://demo.skku.edu/corpus/02_scholarship"]


@pytest.mark.parametrize(
    ("question", "url"),
    [
        ("수강신청 일정 알려줘", "https://demo.skku.edu/corpus/01_course_registration"),
        ("기숙사 신청 방법", "https://demo.skku.edu/corpus/06_dormitory"),
    ],
)
def test_topic_questions_still_answer(question, url, tmp_path):
    _, done = run(question, tmp_path)
    assert done.status == "answered" and done.sources[0].url == url


@pytest.mark.parametrize("question", ["셔틀버스 시간표", "통학버스 시간표 알려줘", "학생식당 운영 시간표"])
def test_non_course_timetables_are_not_course_questions(question):
    assert classify_intent(question) != "timetable"


@pytest.mark.parametrize("question", ["내 시간표 보여줘", "월요일 강의 추천", "인공지능 수업 시간표"])
def test_course_timetables_still_route_to_courses(question):
    assert classify_intent(question) == "timetable"


def test_one_syllable_professor_name_filters_courses(tmp_path):
    assert CatalogTool().search("김교수 강의 어때?") == []
    text, done = run("김교수 강의 어때?", tmp_path)
    assert done.status == "held" and done.sources == []


@pytest.mark.parametrize(
    ("terms", "topic"),
    [
        (["휴학", "신청해"], ["휴학"]),
        (["국가장학금", "장학금", "어디서", "신청하려면"], ["국가장학금"]),
        (["기숙사", "기간이"], ["기숙사"]),
        (["시간표"], ["시간표"]),
    ],
)
def test_topic_terms_drop_generic_words_and_their_endings(terms, topic):
    from app.agent.agents.guide import _topic_terms

    assert _topic_terms(terms) == topic


# ---------------------------------------------------------------- one notice, one deadline
def briefing_deadline(notice_id):
    from app import services

    cards = services.get("briefing").today("u").briefings
    return next(str(c.deadline) for c in cards if c.briefingId == notice_id)


def test_corpus_notice_takes_the_db_deadline_of_the_same_notice(tmp_path):
    text, done = run("국가장학금 신청 기간이 언제야?", tmp_path)
    assert done.deadline == briefing_deadline(5501) and done.deadlineNoticeId == 5501
    _, month, day = (int(p) for p in done.deadline.split("-"))
    assert f"{month}월 {day}일" in text


def test_same_id_with_a_different_topic_keeps_the_corpus_deadline(tmp_path):
    # briefing 5503 is a buddy programme; the dormitory corpus notice must not borrow its date
    _, done = run("기숙사 신청 방법", tmp_path)
    assert done.deadline == "2026-12-20"


def test_followup_deadline_agrees_with_the_first_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    from app.agent import ask

    async def chat(q):
        return [e async for e in ask("u", "consistency", q)]

    first = asyncio.run(chat("국가장학금 신청 기간이 언제야?"))[-1]
    second_events = asyncio.run(chat("그럼 마감일은 언제야?"))
    second = " ".join(e.text for e in second_events if isinstance(e, DeltaEvent))
    assert first.deadline and first.deadline in second


@pytest.mark.parametrize(
    ("deadline", "expected"), [("2026-12-08", "신청은 12월 8일까지입니다."), (None, "방법을 확인하세요.")]
)
def test_render_corpus_fills_or_drops_the_deadline_sentence(deadline, expected):
    from app.agent.core.index import render_corpus

    out = render_corpus("신청은 {deadline}까지입니다. 방법을 확인하세요.", deadline)
    assert out.strip() == expected if deadline is None else expected in out
    assert "{deadline}" not in out
