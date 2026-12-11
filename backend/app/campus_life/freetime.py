"""A student's own free time, from their own timetable draft (rules only, server side).

Used to match open meetups to "my 공강" without exposing anyone's timetable: the lounge returns only a yes/no
`fitsMyFreeTime` for the requesting student, computed from that student's classes. Nobody else's classes are read.
"""

from __future__ import annotations

from datetime import date, datetime, time

DAY_KO = "월화수목금토일"
DAY_START, DAY_END = 9 * 60, 21 * 60  # the window a 공강 meetup is looked for in
MIN_GAP = 30  # a gap shorter than this is not a 공강


def _min(value: str) -> int:
    t = time.fromisoformat(value)
    return t.hour * 60 + t.minute


def _draft(user_id: str) -> list[dict]:
    from app.features.timetable.beta import BetaTimetableService

    try:
        return BetaTimetableService().draft(user_id)["items"]
    except Exception:  # noqa: BLE001 - no catalog/draft: no classes known
        return []


def classes_on(user_id: str, day: date, courses: list[dict] | None = None) -> list[tuple[int, int, str]]:
    weekday = DAY_KO[day.weekday()]
    out = []
    for course in _draft(user_id) if courses is None else courses:
        for block in course.get("times") or []:
            if block.get("day") == weekday:
                out.append((_min(block["start"]), _min(block["end"]), course.get("name", "")))
    return sorted(out)


def gaps(classes: list[tuple[int, int, str]], start: int = DAY_START, end: int = DAY_END) -> list[tuple[int, int]]:
    out, cursor = [], start
    for s, e, _ in classes:
        if s - cursor >= MIN_GAP:
            out.append((cursor, min(s, end)))
        cursor = max(cursor, e)
    if end - cursor >= MIN_GAP:
        out.append((cursor, end))
    return [(a, b) for a, b in out if b > a]


def fits(free: list[tuple[int, int]], start: int, minutes: int) -> bool:
    return any(a <= start and start + minutes <= b for a, b in free)


def course_codes(user_id: str) -> dict[str, str]:
    return {c["code"]: c.get("name", "") for c in _draft(user_id) if c.get("code")}


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def at(day: date, minutes: int, tz) -> datetime:
    return datetime.combine(day, time(minutes // 60, minutes % 60), tz)
