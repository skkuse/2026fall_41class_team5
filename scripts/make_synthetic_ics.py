#!/usr/bin/env python3
"""Write synthetic .ics files for checking the beta import. Dates are relative to today (KST); no real data.

first.ics: three events. second.ics: one moved, one cancelled, one unchanged.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))


def build(now: datetime, second: bool) -> str:
    day = lambda n: now + timedelta(days=n)  # noqa: E731
    utc = lambda value: value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    late = lambda n: day(n).replace(hour=23, minute=59, second=0)  # noqa: E731
    report = late(3 if second else 1)
    quiz = [
        "UID:synthetic-quiz",
        "SUMMARY:[합성] 퀴즈",
        f"DTSTART;VALUE=DATE:{day(2):%Y%m%d}",
    ]
    events = [
        [
            "UID:synthetic-report",
            "SUMMARY:[합성] 보고서 제출",
            f"DTSTART:{utc(report)}",
            f"DTEND:{utc(report)}",
        ],
        quiz
        + [f"DTEND;VALUE=DATE:{day(3):%Y%m%d}"]
        + (["STATUS:CANCELLED"] if second else []),
        [
            "UID:synthetic-team",
            "SUMMARY:[합성] 팀 회의",
            f"DTSTART;TZID=Asia/Seoul:{late(4):%Y%m%dT%H%M%S}",
        ]
        + ["BEGIN:VALARM", "TRIGGER:-PT1H", "DESCRIPTION:Reminder", "END:VALARM"],
    ]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//campus-pilot//synthetic//KO"]
    for event in events:
        lines += ["BEGIN:VEVENT", *event, "END:VEVENT"]
    return "\r\n".join([*lines, "END:VCALENDAR", ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, nargs="?", default=Path("/tmp/cp-ics"))
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(KST)
    for name, second in (("first.ics", False), ("second.ics", True)):
        (out / name).write_bytes(build(now, second).encode())
        print(out / name)


if __name__ == "__main__":
    main()
