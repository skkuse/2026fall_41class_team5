"""Period (교시) <-> clock table loaded from contracts/periods.json (data-derived from the real catalog, NOT official; DG-8)."""

import json
from functools import lru_cache
from pathlib import Path

_PATH = Path(__file__).resolve().parents[3] / "contracts" / "periods.json"


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(_PATH.read_text(encoding="utf-8"))


def clock(period: int) -> tuple[str, str]:
    row = next(p for p in table()["periods"] if p["period"] == period)
    return row["start"], row["end"]


def slot_minutes(start_period: int, end_period: int) -> tuple[int, int]:
    """(start_minute, end_minute) of the whole slot, minutes since 00:00."""
    h, m = map(int, clock(start_period)[0].split(":"))
    h2, m2 = map(int, clock(end_period)[1].split(":"))
    return h * 60 + m, h2 * 60 + m2


def lunch_periods() -> list[int]:
    return table()["lunchPeriods"]


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def period_span(start_minute: int, end_minute: int) -> tuple[int, int] | None:
    """Map a clock block to (startPeriod, endPeriod), or None when the block is irregular.

    A block is regular only if it starts exactly at a period start and ends exactly at a period end
    (so 09:00-11:45 -> (1, 2)). Everything else is flagged 'irregular time' by the caller.
    """
    rows = table()["periods"]
    first = next((r["period"] for r in rows if _minutes(r["start"]) == start_minute), None)
    last = next((r["period"] for r in rows if _minutes(r["end"]) == end_minute), None)
    if first is None or last is None or last < first:
        return None
    return first, last
