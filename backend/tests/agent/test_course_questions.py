"""Course questions over the demo catalog: partial names, days, codes and difficulty narrow the answer."""

import asyncio

import pytest

from app.agent.agents.guide import GuideAgent
from app.agent.tools.catalog import CatalogTool
from app.contracts.chat import DeltaEvent, DoneEvent


@pytest.fixture(autouse=True)
def _demo_catalog(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    monkeypatch.setenv("CP_REVIEW_STATS", str(tmp_path / "absent-stats.json"))
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))


def names(question):
    return [row["name"] for row in CatalogTool().search(question)]


def answer(question):
    async def go():
        return [e async for e in GuideAgent().ask("u", f"course:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("자료구조 수업 언제야?", ["자료구조개론"]),
        ("글쓰기 수업 어려워?", ["글쓰기"]),
        ("소프트웨어 과목", ["소프트웨어공학개론"]),
        ("화요일 수업 뭐 있어?", ["대학영어", "소프트웨어공학개론"]),
        ("수요일 강의", ["인공지능개론", "자료구조개론"]),
        ("금요일 수업", ["글쓰기"]),
    ],
)
def test_partial_names_and_days_narrow_the_catalog(question, expected):
    assert sorted(names(question)) == sorted(expected)


def test_general_course_question_still_lists_courses():
    assert len(names("과목 추천")) == 5


def test_demo_courses_show_their_days_and_times():
    text, done = answer("자료구조 수업 언제야?")
    assert done.status == "answered"
    assert "자료구조개론" in text and "MON" in text and "WED" in text and "시간 미상" not in text


def test_code_question_about_the_professor_is_answered_from_the_course():
    text, done = answer("SWE2015 교수님 누구야?")
    assert done.status == "answered" and "자료구조개론" in text


def test_difficulty_question_without_reviews_says_there_is_not_enough_data():
    text, done = answer("글쓰기 수업 어려워?")
    assert "insufficient data" in text
    assert "대학영어" not in text
