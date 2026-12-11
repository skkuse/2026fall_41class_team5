"""Activity questions: category words pick the category, other words must name the activity (FR-F2 / F3 bridge)."""

import asyncio

import pytest

from app.agent.agents.activity import category_of
from app.agent.agents.guide import GuideAgent
from app.contracts.activity import ActivityCard, ActivityRecommendations
from app.contracts.chat import DeltaEvent, DoneEvent


def card(i, name, category, end=None):
    return ActivityCard(activityId=i, name=name, category=category, campus="both", reason="demo", recruitEnd=end)


class Registry:
    def __init__(self, activities, needs_divisions=False):
        self.activities, self.needs = activities, needs_divisions
        self.categories = []

    async def acall(self, name, *args):
        if name == "activity_recommendations":
            category = args[0] if args else "all"
            self.categories.append(category)
            picked = [a for a in self.activities if category in ("all", a.category)]
            if self.needs:
                picked = [a for a in picked if a.category != "club"]
            return ActivityRecommendations(
                activities=picked, needsClubDivisions=self.needs, generatedAt="2026-12-06T00:00:00+09:00"
            )
        return []

    def call(self, name, *args):
        return []


SEED = [
    card(1, "캠퍼스 해커톤", "external", "2026-12-11"),
    card(2, "글로벌 버디", "extracurricular", "2026-12-16"),
    card(3, "교내 해커톤 서포터즈", "student_council"),
    card(4, "인공지능 동아리", "club", "2026-12-20"),
]


def ask(question, registry, monkeypatch):
    monkeypatch.setattr(GuideAgent, "_tools", lambda self, user_id, trace: registry)

    async def go():
        return [e async for e in GuideAgent().ask("u", f"act:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.mark.parametrize(
    ("question", "category"),
    [
        ("동아리 추천해줘", "club"),
        ("대외활동 추천", "external"),
        ("비교과 프로그램 추천", "extracurricular"),
        ("학생회 활동 있어?", "student_council"),
        ("활동 추천해줘", "all"),
        ("해커톤 추천", "all"),
    ],
)
def test_category_words(question, category):
    assert category_of(question) == category


def test_category_question_lists_activities_with_their_recruit_deadline(monkeypatch):
    registry = Registry(SEED)
    text, done = ask("대외활동 추천", registry, monkeypatch)
    assert registry.categories == ["external"]
    assert done.status == "answered"
    assert "캠퍼스 해커톤" in text and "2026-12-11" in text and "합성" in text
    assert [(s.title, s.url) for s in done.sources] == [("활동 추천 (데모)", "synthetic")]


def test_general_question_lists_up_to_three(monkeypatch):
    text, done = ask("활동 추천해줘", Registry(SEED), monkeypatch)
    assert done.status == "answered"
    assert (
        sum(name in text for name in ("캠퍼스 해커톤", "글로벌 버디", "교내 해커톤 서포터즈", "인공지능 동아리")) == 3
    )
    assert "상시 모집" in text  # no recruit end date is stated as such, not invented


def test_topic_word_must_name_the_activity(monkeypatch):
    text, done = ask("해커톤 추천", Registry(SEED), monkeypatch)
    assert done.status == "answered"
    assert "해커톤" in text and "글로벌 버디" not in text


def test_unknown_topic_is_held(monkeypatch):
    text, done = ask("봉사 활동 추천", Registry(SEED), monkeypatch)
    assert done.status == "held"
    assert "해커톤" not in text


def test_club_question_without_divisions_asks_to_choose_them(monkeypatch):
    text, done = ask("동아리 추천해줘", Registry(SEED, needs_divisions=True), monkeypatch)
    assert done.status == "held"
    assert "분과" in text
    assert done.sources == []


def test_extracurricular_question_is_not_read_as_a_topic(monkeypatch):
    text, done = ask("비교과 프로그램 추천", Registry(SEED), monkeypatch)
    assert done.status == "answered" and "글로벌 버디" in text


def club(i, name, division):
    return ActivityCard(activityId=i, name=name, category="club", division=division, campus="both", reason="demo")


CLUBS = [
    club(10, "인공지능 동아리", "science_tech"),
    club(11, "보드게임 동아리", "hobby"),
    club(12, "토론 동아리", "academic_social"),
]


def test_a_named_division_without_chosen_divisions_names_that_division(monkeypatch):
    text, done = ask("학술 동아리 추천", Registry(CLUBS, needs_divisions=True), monkeypatch)
    assert done.status == "held"
    assert "학술" in text and "분과" in text


@pytest.mark.parametrize(
    ("question", "name"), [("코딩 동아리 있어?", "인공지능 동아리"), ("학술 동아리 추천", "토론 동아리")]
)
def test_a_named_division_filters_the_clubs(question, name, monkeypatch):
    text, done = ask(question, Registry(CLUBS), monkeypatch)
    assert done.status == "answered", text
    assert name in text
    assert all(other.name not in text for other in CLUBS if other.name != name)
