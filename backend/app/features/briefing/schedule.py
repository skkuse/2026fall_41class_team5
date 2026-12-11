"""When Today's Pick changes in daily mode (FR-F3-01, NFR-PER-11; schedule proposal in docs/worklogs/p2/roadmap.md).

`CP_BRIEFING_DAILY=1` turns daily mode on: the early-morning job (`daily.py`) collects notices and saves each active
user's list at `run_at`; the API shows that list from `publish_at` until the next one. Off (default): every request
ranks live, as before. Times are KST and come from `config/weights/curation.yaml` (`daily:`).
"""

import os
from datetime import date, datetime, time, timedelta
from typing import Any

from app.fakes.state import KST, today

from .scoring import curation_config


def enabled() -> bool:
    return os.getenv("CP_BRIEFING_DAILY", "0") == "1"


def settings() -> dict[str, Any]:
    return curation_config()["daily"]


def _clock_time(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def brief_date(now: datetime | None = None) -> date:
    """The day whose list is current: a list made for day D is shown from D `publish_at` until D+1 `publish_at`.

    With `CP_FAKE_TODAY` (a frozen date without a time) the frozen day's list is current all day.
    """
    if os.getenv("CP_FAKE_TODAY"):
        return today()
    now = now or datetime.now(KST)
    published = now.time() >= _clock_time(settings()["publish_at"])
    return now.date() if published else now.date() - timedelta(days=1)


def next_slot(now: datetime, *, run_at: str, every_hours: int) -> tuple[datetime, bool]:
    """The first job slot after `now` and whether it makes the lists.

    Slots start at `run_at` each day and repeat every `every_hours` within that day; only the `run_at` slot makes the
    lists, so extra collections never change Today's Pick before the next morning.
    """
    if not 1 <= every_hours <= 24:
        raise ValueError(f"every_hours must be 1..24, got {every_hours}")
    first, step = _clock_time(run_at), timedelta(hours=every_hours)
    for offset in (-1, 0, 1):
        start = datetime.combine(now.date() + timedelta(days=offset), first, tzinfo=now.tzinfo)
        slot = start
        while slot < start + timedelta(days=1):
            if slot > now:
                return slot, slot == start
            slot += step
    raise AssertionError("unreachable: tomorrow's run_at is always after now")
