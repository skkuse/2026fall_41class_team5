"""Orchestrator (FR-AGT-01): classify the question, plan which agents run in which order, and hand the turn on.

The plan is plain data so it can be traced and tested: each step names an agent and the one tool it may call
first. A step that cannot answer leaves the turn unfinished and the next step runs; the knowledge agent is the
last step of every plan and always ends the turn (answer, hold, or timeout).
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.contracts import chat as C

from ..tools.catalog import mentions_course, mentions_course_prefix
from .common import Turn, _asks_deadline, _is_agenda_question


@dataclass(frozen=True)
class Step:
    agent: str
    tool: str

    def __str__(self) -> str:
        return f"{self.agent}:{self.tool}"


_KNOWLEDGE = Step("knowledge", "notice_search")
PLANS: dict[str, tuple[Step, ...]] = {
    "timetable": (Step("timetable", "course_search"),),
    "activity": (Step("activity", "activity_recommendations"), _KNOWLEDGE),
    "briefing": (Step("curation", "briefing_deadlines"), _KNOWLEDGE),
    "campus_info": (_KNOWLEDGE,),
}


def _beta_enabled() -> bool:
    return os.getenv("CP_BETA") == "1"


_SMALLTALK = re.compile(
    r"(안녕(하세요|하십니까)?|반가워(요)?|반갑습니다|고마워(요)?|고맙습니다|감사(합니다|해요)?|thanks|thankyou"
    r"|(너는?)?(뭐|무엇을|뭘)(할수있|도와줄수있)(어|어요|나요|니)|whatcanyoudo|ㅎㅇ|하이|hi|hello|hey"
    r"|(너|넌|당신)(는|은)?(누구|뭐|정체가뭐)(야|니|예요|세요|임|에요)?|whoareyou)+"
)
_THANKS = re.compile(r"고마|고맙|감사|thank")


def smalltalk_reply(question: str) -> str:
    """Thanks get a thanks reply; a greeting or "who are you" gets the introduction."""
    if _THANKS.search(question.casefold()):
        return "천만에요! 학사·장학·활동·시간표에 대해 더 궁금한 게 있으면 물어보세요."
    return "반가워요! 저는 Campus Pilot이에요. 학사·장학·활동·시간표처럼 캠퍼스 생활에 관한 질문을 학교 자료로 도와드릴게요."


def _is_beta_smalltalk(question: str) -> bool:
    """Whole message only: a greeting in front of a real question must still be answered."""
    return _SMALLTALK.fullmatch(re.sub(r"[^0-9a-z가-힣ㄱ-ㅎ]", "", question.casefold())) is not None


# "시간표" of a bus, cafeteria or library is campus information, not a course timetable.
_NON_COURSE_SCHEDULES = ("셔틀", "버스", "통학", "지하철", "열차", "식당", "학식", "도서관", "열람실", "운행")


def classify_intent(question: str) -> str:
    """Offline intent routing; rules stay code and are deliberately explainable."""
    if any(term in question for term in ("날씨", "맛집", "주식", "영화", "축구", "여행", "범위밖")):
        return "out_of_scope"
    non_course = any(term in question for term in _NON_COURSE_SCHEDULES) and not any(
        term in question for term in ("강의", "과목", "수업", "교수", "수강")
    )
    if not non_course and (
        any(term in question for term in ("시간표", "수강 과목", "강의", "과목", "수강편람", "수업", "교수"))
        or re.search(r"\b[A-Za-z]{2,}\d{3,}\b", question)
        or any(day in question for day in ("월요일", "화요일", "수요일", "목요일", "금요일"))
        or mentions_course(question)
    ):
        return "timetable"
    if any(term in question for term in ("동아리", "활동", "대외활동", "추천")):
        return "activity"
    if (
        any(term in question for term in ("브리핑", "마감", "알림"))
        or _asks_deadline(question)
        or _is_agenda_question(question)
    ):
        return "briefing"
    if mentions_course_prefix(question):  # checked last: "인공지능 공모전 마감" is not a course question
        return "timetable"
    return "campus_info"


_NOTICES = Step("notices", "notice_search")
_ACTIVITY_DEADLINE = Step("activity_deadline", "activity_recommendations")


def plan(intent: str, question: str = "") -> tuple[Step, ...]:
    # "국가장학금 마감 언제야?" names a topic: the official notices (freshest source, FR-F2-05) come before
    # today's briefing list; "이번 주에 뭐 해야 해?" is about the list itself.
    if intent == "briefing" and question and not _is_agenda_question(question):
        # "해커톤 마감" is an activity's recruit deadline; the activity step only answers when the topic names one.
        return (_NOTICES, Step("curation", "briefing_deadlines"), _ACTIVITY_DEADLINE, _KNOWLEDGE)
    return PLANS.get(intent, (_KNOWLEDGE,))


class Orchestrator:
    def __init__(self, agents: dict[str, object]):
        self.agents = agents

    async def run(self, turn: Turn, steps: tuple[Step, ...]) -> AsyncIterator[C.ChatEvent]:
        turn.trace.add("plan", steps=[str(step) for step in steps])
        for index, step in enumerate(steps):
            if index:
                turn.trace.add("handoff", agent=step.agent)
            async for event in self.agents[step.agent].run(turn):
                yield event
            if turn.finished:
                return
