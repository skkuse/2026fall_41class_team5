"""Activity agent: recommends clubs and programmes from the (synthetic) activity service (FR-AGT-01).

Category words (동아리, 대외활동, 비교과, 학생회) choose the service category; any other topic word must appear in
the activity name. Up to three activities are listed with the recruit deadline exactly as the service gives it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.contracts import chat as C

from ..core.evidence import normalize_query
from ..core.verifier import SourceText
from .common import Turn, _is_generic, _topic_terms

SOURCE_ID = "synthetic"
SOURCE_TITLE = "활동 추천 (데모)"

# Checked in order: "대외활동" must win over "활동".
_CATEGORIES = (
    ("대외활동", "external"),
    ("공모전", "external"),
    ("동아리", "club"),
    ("비교과", "extracurricular"),
    ("학생회", "student_council"),
)
_ACTIVITY_WORDS = frozenset(
    {
        "동아리",
        "대외활동",
        "공모전",
        "비교과",
        "비교",  # what the particle rule leaves of "비교과" (과 is stripped)
        "프로그램",
        "학생회",
        "활동",
        "추천",
        "모집",
        "참여",
        "가입",
        "들만한",
        "할만한",
    }
)
_NEEDS_DIVISIONS = "동아리 추천은 관심 있는 동아리 분과를 먼저 골라야 해요. 활동 화면에서 분과를 선택해 주세요."
_LIMIT = 3
# Club divisions named in a question (contract `division` codes); "코딩 동아리" is a science/tech club.
_DIVISIONS = (
    ("학술", "academic_social", "학술"),
    ("토론", "academic_social", "학술"),
    ("사회", "academic_social", "학술"),
    ("코딩", "science_tech", "과학기술"),
    ("프로그래밍", "science_tech", "과학기술"),
    ("과학", "science_tech", "과학기술"),
    ("기술", "science_tech", "과학기술"),
    ("공연", "performing_arts", "공연예술"),
    ("연극", "performing_arts", "공연예술"),
    ("춤", "performing_arts", "공연예술"),
    ("댄스", "performing_arts", "공연예술"),
    ("밴드", "instrumental", "악기"),
    ("악기", "instrumental", "악기"),
    ("음악", "instrumental", "악기"),
    ("운동", "sports", "체육"),
    ("스포츠", "sports", "체육"),
    ("체육", "sports", "체육"),
    ("봉사", "volunteer", "봉사"),
    ("종교", "religion", "종교"),
    ("취미", "hobby", "취미"),
    ("창작", "culture_creation", "문화창작"),
    ("문화", "culture_creation", "문화창작"),
)


def division_of(question: str) -> tuple[str, str] | None:
    """(division code, Korean label) of a club division named in the question, if any."""
    return next(((code, label) for word, code, label in _DIVISIONS if word in question), None)


def category_of(question: str) -> str:
    return next((category for word, category in _CATEGORIES if word in question), "all")


def topic_words(question: str) -> list[str]:
    """Words naming what kind of activity is wanted (해커톤, 봉사), without category and request words."""
    terms = _topic_terms([t.casefold() for t in normalize_query(question).terms])
    return [t for t in terms if not _is_generic(t, _ACTIVITY_WORDS)]


def _line(card) -> str:
    end = getattr(card, "recruitEnd", None)
    when = f"모집 마감 {end}" if end else "상시 모집"
    return f"{card.name}({when})"


class ActivityAgent:
    """Recommends activities; with `deadline_only` it answers "해커톤 마감" and never lists unrelated activities."""

    def __init__(self, deadline_only: bool = False):
        self.deadline_only = deadline_only
        self.name = "activity_deadline" if deadline_only else "activity"

    async def run(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        category = category_of(turn.question)
        if self.deadline_only and category == "all" and not topic_words(turn.question):
            return  # "휴학 마감" names no activity: the knowledge agent answers or holds
        try:
            result = await turn.registry.acall("activity_recommendations", category)
        except Exception:
            return
        activities = list(getattr(result, "activities", None) or [])
        if category != "all":
            activities = [a for a in activities if getattr(a, "category", category) == category]
        division = division_of(turn.question) if category == "club" else None
        if division:
            if getattr(result, "needsClubDivisions", False):
                text = f"{division[1]} 분과 동아리를 추천하려면 활동 화면에서 관심 분과로 {division[1]}을(를) 먼저 선택해 주세요."
                for event in turn.held(text):
                    yield event
                return
            activities = [a for a in activities if getattr(a, "division", None) == division[0]]
        topic = [] if division else topic_words(turn.question)
        if topic:
            activities = [a for a in activities if any(word in a.name.casefold() for word in topic)]
        if self.deadline_only:
            activities = [a for a in activities if getattr(a, "recruitEnd", None)]
        if not activities:
            if self.deadline_only:
                return
            if category == "club" and not topic and getattr(result, "needsClubDivisions", False):
                for event in turn.held(_NEEDS_DIVISIONS):
                    yield event
            return  # no activity on this topic: the knowledge agent searches notices next
        picked = [_line(card) for card in activities[:_LIMIT]]
        text = f"※ 데모(합성) 활동 자료예요. 추천 활동: {', '.join(picked)} [1]."
        turn.trace.add("source", source_id=SOURCE_ID)
        events = turn.answer(SourceText(1, "\n".join(picked), True, SOURCE_TITLE, SOURCE_ID), text)
        for event in events or ():
            yield event
