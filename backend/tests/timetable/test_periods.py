import pytest

from app.contracts import periods


def mins(hhmm):
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def test_table_is_the_data_derived_75_minute_blocks():
    rows = periods.table()["periods"]
    assert [r["start"] for r in rows] == ["09:00", "10:30", "12:00", "13:30", "15:00", "16:30"]
    assert all(mins(r["end"]) - mins(r["start"]) == 75 for r in rows)
    assert "DATA-DERIVED" in periods.table()["_assumption"] and "unconfirmed" in periods.table()["_assumption"]


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("09:00", "10:15", (1, 1)),
        ("16:30", "17:45", (6, 6)),
        ("09:00", "11:45", (1, 2)),
        ("12:00", "14:45", (3, 4)),
        ("15:00", "17:45", (5, 6)),
        ("18:00", "20:45", None),  # evening
        ("09:00", "09:50", None),  # 50-minute block
        ("09:30", "10:15", None),  # off-grid start
        ("10:30", "10:15", None),
    ],
)
def test_period_span(start, end, expected):
    assert periods.period_span(mins(start), mins(end)) == expected
