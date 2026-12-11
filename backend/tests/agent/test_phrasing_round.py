"""Everyday phrasings: verb endings, synonyms and agenda words must not change which source answers."""

import asyncio

import pytest

from app.agent.agents.common import _is_agenda_question, _topic_terms
from app.agent.agents.guide import GuideAgent, classify_intent
from app.contracts.chat import DeltaEvent, DoneEvent
from app.features.notices import NoticeStore


def answer(question, tmp_path):
    agent = GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db"))

    async def go():
        return [e async for e in agent.ask("u", f"phrase:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize(
    ("terms", "topic"),
    [
        (["졸업하려면", "학점"], ["졸업", "학점"]),
        (["교환학생", "가려면"], ["교환학생"]),
        (["수강신청", "언제부터야"], ["수강신청"]),
    ],
)
def test_verb_endings_reduce_to_their_topic(terms, topic):
    assert _topic_terms(terms) == topic


@pytest.mark.parametrize(
    ("question", "agenda"),
    [
        ("이번 주에 뭐 해야 해?", True),
        ("오늘 뭐 해야 돼?", True),
        ("이번 주 마감 뭐 있어?", True),
        ("다음 주에 마감되는 거 있어?", True),
        ("교환학생 가려면 뭐 해야 해?", False),
        ("장학금 받으려면 뭐 해야 해?", False),
    ],
)
def test_agenda_means_no_other_topic(question, agenda):
    assert _is_agenda_question(question) is agenda


def test_topic_question_with_agenda_words_is_not_a_briefing():
    assert classify_intent("교환학생 가려면 뭐 해야 해?") == "campus_info"


@pytest.mark.parametrize(
    ("question", "url"),
    [
        ("수강 정정 기간", "https://demo.skku.edu/corpus/03_add_drop"),
        ("드랍 기간 언제야?", "https://demo.skku.edu/corpus/03_add_drop"),
        ("수강신청 언제부터야?", "https://demo.skku.edu/corpus/01_course_registration"),
        ("교환학생 가려면 뭐 해야 해?", "https://demo.skku.edu/corpus/05_exchange"),
        ("졸업하려면 몇 학점 들어야 해?", "https://demo.skku.edu/corpus/04_graduation"),
    ],
)
def test_everyday_phrasings_find_the_same_source(question, url, tmp_path):
    text, done = answer(question, tmp_path)
    assert done.status == "answered", text
    assert done.sources[0].url == url


def test_next_week_lists_deadlines_of_next_week(tmp_path):
    text, done = answer("다음 주에 마감되는 거 있어?", tmp_path)
    assert done.status == "answered"
    assert done.sources[0].url == "briefing:today"
