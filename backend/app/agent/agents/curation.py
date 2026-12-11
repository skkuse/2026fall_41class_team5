"""Curation agent: answers "what is due" questions from today's briefing deadlines (FR-AGT-01)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date, timedelta

from app.contracts import chat as C

from ..core.evidence import query_has_sufficient_match
from ..core.verifier import SourceText
from .common import _AGENDA_DAYS, Turn, _is_agenda_question, agenda_window

SOURCE_ID = "briefing:today"
SOURCE_TITLE = "오늘의 Pick 마감 목록"


def _days_left_in_month(dated: list) -> int:
    """Days from today to the month's last day; today is read off a card (deadline minus D-day), never the clock."""
    for card in dated:
        if card.dday is None:
            continue
        try:
            today = date.fromisoformat(str(card.deadline)[:10]) - timedelta(days=card.dday)
        except ValueError:
            continue
        first_next = date(today.year + today.month // 12, today.month % 12 + 1, 1)
        return (first_next - today).days - 1
    return _AGENDA_DAYS


def briefing_answer(question: str, cards: list) -> tuple[str, str]:
    """Answer text and the exact source text it was built from (dates are copied, never computed)."""
    dated = sorted((c for c in cards if c.deadline), key=lambda c: c.deadline)
    if _is_agenda_question(question):
        window = agenda_window(question)
        low, high, label = {
            "tomorrow": (0, 1, "내일까지 마감되는 일"),
            "month": (0, _days_left_in_month(dated), "이번 달 안에 마감되는 일"),
            "next_week": (_AGENDA_DAYS + 1, 2 * _AGENDA_DAYS, "다음 주에 마감되는 일"),
        }.get(window, (0, _AGENDA_DAYS, "이번 주 안에 마감되는 일"))
        week = [c for c in dated if c.dday is not None and low <= c.dday <= high]
        picked = (week or dated or list(cards))[:3]
        # Say plainly that nothing falls in the asked window before listing the nearest deadlines.
        head = label if week else f"{label}은 없어요. 가까운 마감 일정"
    else:
        picked = (dated or list(cards))[:1]
        head = "오늘 확인할 마감 정보"
    items = []
    for card in picked:
        when = f" {card.deadline} 마감" if card.deadline else ""
        dday = f"(D-{card.dday})" if card.deadline and card.dday is not None and card.dday > 0 else ""
        items.append(f"「{card.title}」{when}{dday}")
    return f"{head}: {', '.join(items)} [1].", "\n".join(items)


class CurationAgent:
    name = "curation"

    async def run(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        try:
            result = await turn.registry.acall("briefing_deadlines")
        except Exception:
            result = []
        cards = result if isinstance(result, list) else getattr(result, "briefings", [])
        if cards and not _is_agenda_question(turn.question):
            # The title names what is due; a summary may merely mention the topic (버디 "교환학생과 ...").
            cards = [c for c in cards if query_has_sufficient_match(turn.question, [c.title])]
        if not cards:
            return  # nothing due on this topic: the knowledge agent searches notices next
        text, source_text = briefing_answer(turn.question, cards)
        turn.trace.add("source", source_id=SOURCE_ID)
        events = turn.answer(SourceText(1, source_text, True, SOURCE_TITLE, SOURCE_ID), text)
        for event in events or ():
            yield event
