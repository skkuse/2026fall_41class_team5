"""Conversation round: personal data never steers retrieval, short follow-ups keep the topic, two-part questions."""

import asyncio

import pytest

from app.agent import ask
from app.agent.agents.orchestrator import _is_beta_smalltalk
from app.agent.core.session import is_followup
from app.contracts.chat import DeltaEvent, DoneEvent


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    monkeypatch.setenv("CP_REVIEW_STATS", str(tmp_path / "absent-stats.json"))


def turn(session, question):
    async def go():
        return [e async for e in ask("conv-user", session, question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize(
    "question",
    [
        "내 학번은 2021312345인데 장학금 신청 방법 알려줘",
        "student@skku.edu로 연락 줘 장학금 신청 방법",
        "010-1234-5678 장학금 신청",
    ],
)
def test_personal_data_in_the_question_does_not_block_the_answer(question):
    text, done = turn(f"pii:{question}", question)
    assert done.status == "answered", text
    assert done.sources[0].url == "https://demo.skku.edu/corpus/02_scholarship"
    for secret in ("2021312345", "student@skku.edu", "010-1234-5678"):
        assert secret not in text


@pytest.mark.parametrize("question", ["교수님은?", "어려워?", "그럼 몇 학점이야?", "그거 언제야?", "시간은?"])
def test_short_questions_about_the_previous_topic_are_followups(question):
    assert is_followup(question)


@pytest.mark.parametrize("question", ["졸업요건이 궁금해요", "기숙사 신청 방법", "자료구조 수업 언제야?"])
def test_questions_with_their_own_topic_are_not_followups(question):
    assert not is_followup(question)


def test_course_followups_keep_the_course():
    turn("course-follow", "자료구조 수업 언제야?")
    text, done = turn("course-follow", "교수님은?")
    assert done.status == "answered" and "자료구조개론" in text and "글쓰기" not in text
    text, done = turn("course-follow", "어려워?")
    assert "insufficient data" in text


def test_graduation_followup_with_a_pointing_word():
    turn("grad-follow", "졸업요건이 궁금해요")
    text, done = turn("grad-follow", "그럼 몇 학점이야?")
    assert done.status == "answered" and done.sources[0].url == "https://demo.skku.edu/corpus/04_graduation"


def test_two_part_question_cites_both_sources():
    text, done = turn("two-part", "기숙사 신청 방법 그리고 수강신청 일정")
    assert done.status == "answered", text
    assert {s.url for s in done.sources} == {
        "https://demo.skku.edu/corpus/06_dormitory",
        "https://demo.skku.edu/corpus/01_course_registration",
    }


def test_two_topics_without_a_joining_word_still_need_one_source():
    _, done = turn("one-doc", "계절학기 수강신청 언제야?")
    assert done.status == "held"


@pytest.mark.parametrize(
    ("question", "url"),
    [
        ("scholarship deadline?", "https://demo.skku.edu/corpus/02_scholarship"),
        ("dormitory application", "https://demo.skku.edu/corpus/06_dormitory"),
    ],
)
def test_english_keywords_find_the_korean_source(question, url):
    _, done = turn(f"en:{question}", question)
    assert done.status == "answered" and done.sources[0].url == url


@pytest.mark.parametrize("question", ["ㅎㅇ", "하이", "hi", "hello"])
def test_short_greetings_are_small_talk(question):
    assert _is_beta_smalltalk(question)


def test_followup_label_keeps_the_students_word_order():
    from app.agent.core.session import topic_label, topic_terms

    assert topic_label(topic_terms("자료구조 수업 언제야?")) == "자료구조 수업"
