"""Flow W: "이번 주에 뭐 해야 해?" -> this KST week (Mon–Sun): my schedule + open opportunities that fit a student.

- 내 일정: the student's own imported .ics / added items (the same data as the today flow), by day. Not connected ->
  a link to import a calendar; nothing is guessed.
- 관심 분야 모집: the verified official notices the home shows (`campus_life.notices.verified`): official site,
  closing date confirmed on the source page, not closed, hiring/staff/faculty notices excluded. Graduate-only notices
  are dropped too. The closing time is shown only when the title states it; otherwise only the date.
- A notice closing next week is listed separately with that week's own range.
No LLM; rules only.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from app.campus_life.provider import KST

from .base import FlowContext, FlowReply
from .today import ICS_SOURCE, MIXED_SOURCE, TodayFlow, _Item

_WEEK = re.compile(r"이번\s*주|금주|이번주|this\s*week", re.I)
_TOPIC = re.compile(r"뭐\s*해야|할\s*일|해야\s*(?:할|하는|돼|되)|일정|마감|챙겨|스케줄|계획", re.I)
_OTHER = re.compile(r"장학|동아리|학식|식단|날씨|셔틀|도서관|졸업|시간표\s*(?:짜|만들|추천|설계)")
_GRADUATE_ONLY = re.compile(r"대학원생|박사과정|석사과정|박사후|대학원\s*(?:신입생|재학생)")
_NOT_STUDENTS = re.compile(r"입주기업|기업\s*모집|업체|채용|교직원|연구원\s*모집")
_TARGET = (
    ("신입생", "신입생"),
    ("학부생", "학부생"),
    ("학부", "학부생"),
    ("재학생", "재학생"),
    ("전체 학생", "전체 학생"),
    ("자립준비청년", "자립준비청년(원문에서 자격 확인)"),
)
_DAYS = "월화수목금토일"
_IMPORT = "[일정 가져오기](/campus-life)"
_MAX_NOTICES = 5
_OPTIONS = Path(__file__).resolve().parents[5] / "contracts" / "onboarding-options.json"


def week_of(day: date) -> tuple[date, date]:
    """Monday..Sunday (KST calendar) containing `day`."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def _range(start: date, end: date) -> str:
    return f"{start.month}월 {start.day}일({_DAYS[start.weekday()]})–{end.month}월 {end.day}일({_DAYS[end.weekday()]})"


def _day(d: date) -> str:
    return f"{d.month}월 {d.day}일({_DAYS[d.weekday()]})"


def closing_text(deadline: datetime, title: str) -> str:
    """The closing date, plus the time only when the notice title itself states that time."""
    stated = f"{deadline:%H:%M}" in title or f"{deadline.hour}시" in title
    return f"{_day(deadline.date())} {deadline:%H:%M}" if stated else f"{_day(deadline.date())} (시간 미표기)"


def target_text(title: str) -> str:
    for word, label in _TARGET:
        if word in title:
            return label
    return "원문에서 확인"


def _interest_labels() -> dict[str, str]:
    try:
        data = json.loads(_OPTIONS.read_text(encoding="utf-8"))
        return {o["id"]: o["label"] for o in data.get("interests", [])}
    except (OSError, ValueError, KeyError):
        return {}


class WeekFlow:
    name = "week"

    def __init__(self, today_flow: TodayFlow | None = None, notices=None, interests=None):
        self._today = today_flow or TodayFlow()
        self._notices = notices  # (interests, now) -> {"opportunities": [...], "school": [...]}; tests inject
        self._interests = interests  # user_id -> list[str]; tests inject

    def starts(self, text: str) -> bool:
        return bool(_WEEK.search(text) and _TOPIC.search(text) and not _OTHER.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        if not self.starts(text):
            return None
        start, end = week_of(ctx.today)
        next_start, next_end = start + timedelta(days=7), end + timedelta(days=7)
        _, items, _, has_events, ev_sources = self._today._load(ctx.user_id, start)
        sources: list[tuple[str, str]] = []
        lines = [f"**이번 주** {_range(start, end)} 기준이에요 (한국 시간)."]

        lines += ["", "**내 일정**"]
        if not has_events:
            lines.append(f"- 연결된 개인 일정이 없어 과제·시험은 확인하지 못했어요. {_IMPORT}")
        else:
            cite = 0
            for name, url in ev_sources:
                if (name, url) in (ICS_SOURCE, MIXED_SOURCE):
                    sources.append((name, url))
                    cite = len(sources)
            mine = self._in(items, start, end, ctx.today)
            if not mine:
                lines.append("- 이번 주에 남은 개인 일정이 없어요.")
            for item in mine:
                moment = item.end if item.kind == "assignment_due" else item.start
                lines.append(f"- {_day(moment.date())} {item.when()} · {item.title} [{cite}]")

        now = datetime.combine(ctx.today, datetime.now(KST).time(), KST)
        interests = self._user_interests(ctx.user_id)
        found = self._open_notices(interests, now)
        this_week = [n for n in found if start <= n["closes"].date() <= end]
        later = [n for n in found if next_start <= n["closes"].date() <= next_end]
        labels = _interest_labels()

        def block(rows: list[dict]) -> list[str]:
            out = []
            for n in rows[:_MAX_NOTICES]:
                sources.append((n["title"], n["url"]))
                matched = [labels.get(i, i) for i in n.get("matchedInterests") or []]
                if matched:
                    reason = f"관심 분야({', '.join(matched)})와 관련"
                elif n.get("category") in ("scholarship", "academic"):
                    reason = "장학·학사 공고, 마감이 가까워요"
                else:
                    reason = "관심 분야와 직접 맞지는 않지만 마감이 가까워요"
                out.append(
                    f"- **{n['title']}** — 마감 {closing_text(n['closes'], n['title'])} · 대상: {target_text(n['title'])}"
                    f" · 이유: {reason} [{len(sources)}]"
                )
            return out

        lines += ["", "**관심 분야 모집** (이번 주 마감)"]
        lines += block(this_week) or ["- 이번 주에 마감되는, 마감일이 확인된 모집 공고가 없어요."]
        if later:
            lines += ["", f"**다음 주** {_range(next_start, next_end)} 마감"]
            lines += block(later)
        lines += [
            "",
            "공고는 학교 공식 홈페이지에서 마감일을 확인한 것만 보여요. 채용·교직원·대학원생·기업 대상 공고는 뺐어요.",
        ]
        return FlowReply(
            "\n".join(lines),
            "answered",
            sources,
            None,
            {"llm": "none", "tools": ["campus_life.today", "notices.verified"], "flow": "week"},
        )

    @staticmethod
    def _in(items: list[_Item], start: date, end: date, today: date) -> list[_Item]:
        def moment(i: _Item) -> date:
            return (i.end if i.kind == "assignment_due" else i.start).date()

        return sorted(
            (i for i in items if i.kind != "timetable" and max(start, today) <= moment(i) <= end),
            key=lambda i: i.sort_key,
        )

    def _user_interests(self, user_id: str) -> list[str]:
        if self._interests is not None:
            return list(self._interests(user_id))
        from app.shared import profile_store

        profile = profile_store.get(user_id)
        return list(getattr(profile, "interests", None) or [])

    def _open_notices(self, interests: list[str], now: datetime) -> list[dict]:
        if self._notices is not None:
            found = self._notices(interests, now)
        else:
            from app.campus_life.notices import verified

            try:
                found = verified(interests, now)
            except Exception:  # noqa: BLE001 - notices DB missing: the schedule part still answers
                found = {"opportunities": [], "school": []}
        rows = []
        for n in [*found.get("opportunities", []), *found.get("school", [])]:
            if _GRADUATE_ONLY.search(n["title"]) or _NOT_STUDENTS.search(n["title"]):
                continue
            rows.append({**n, "closes": datetime.fromisoformat(n["deadline"]).astimezone(KST)})
        rows.sort(key=lambda n: (not n.get("matchedInterests"), n["closes"]))
        return rows
