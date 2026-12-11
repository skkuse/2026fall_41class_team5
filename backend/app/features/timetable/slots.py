"""Period <-> minute seam. Conflicts and conditions use real clock minutes; the API Slot stays period-based.

Periods follow contracts/periods.json (09:00 + 90-minute steps, 75-minute blocks); past the table the same
cadence continues (7교시 18:00, 8교시 19:30, ...), so an evening or 50-minute block still maps to the
periods it covers.
"""

from app.contracts.periods import lunch_periods, slot_minutes, table

_FIRST = 9 * 60
_STEP = 90
_MAX_PERIOD = 14


def interval(start_period: int, end_period: int) -> tuple[int, int]:
    rows = table()["periods"]
    last = rows[-1]["period"]
    if start_period <= last and end_period <= last:
        return slot_minutes(start_period, end_period)
    return _FIRST + _STEP * (start_period - 1), _FIRST + _STEP * (end_period - 1) + 75


def covering(start_minute: int, end_minute: int) -> tuple[int, int]:
    """Periods a clock block overlaps (clamped to 1..14): 09:00-09:50 -> (1, 1), 18:00-19:15 -> (7, 7)."""
    first = (start_minute - _FIRST) // _STEP + 1
    last = (end_minute - 1 - _FIRST) // _STEP + 1
    first = min(max(first, 1), _MAX_PERIOD)
    return first, min(max(last, first), _MAX_PERIOD)


def blocks(course) -> list[tuple[str, int, int]]:
    """Clock blocks (day, start, end) of a course: the catalog's real times, else its periods."""
    if course.times:
        return list(course.times)
    return [(day, *interval(start, end)) for day, start, end in course.schedule]


def includes_lunch(start_period: int, end_period: int) -> bool:
    return any(start_period <= period <= end_period for period in lunch_periods())


def overlaps_lunch(start_minute: int, end_minute: int) -> bool:
    return any(max(start_minute, lo) < min(end_minute, hi) for lo, hi in (interval(p, p) for p in lunch_periods()))
