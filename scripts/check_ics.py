#!/usr/bin/env python3
"""Print only the SHAPE of an .ics file (counts and property names): no titles, descriptions, UIDs or URLs.

Nothing is stored or sent. Safe to share the output when checking a real calendar export.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.campus_life.ics import _property, _unfold, parse_calendar
from app.errors import ApiError


def shape(raw: bytes) -> list[str]:
    counts: Counter[str] = Counter()
    depth: list[str] = []
    for line in _unfold(raw.decode("utf-8-sig", errors="replace")):
        parsed = _property(line)
        if not parsed:
            continue
        name, params, value = parsed
        if name == "BEGIN":
            depth.append(value.strip().upper())
            counts[f"component {depth[-1]}"] += 1
        elif name == "END" and depth:
            depth.pop()
        elif depth and depth[-1] == "VEVENT":
            if re.fullmatch(r"[A-Z-]{1,30}", name):
                counts[f"property {name}"] += 1
            if name in ("DTSTART", "DTEND"):
                form = (
                    "date"
                    if re.fullmatch(r"\d{8}", value.strip())
                    else "UTC"
                    if value.endswith("Z")
                    else "local"
                )
                zone = params.get("TZID", "")
                zone = (
                    zone
                    if re.fullmatch(r"[A-Za-z_]+/[A-Za-z_]+", zone)
                    else ("other" if zone else "none")
                )
                counts[f"{name} form={form} tzid={zone}"] += 1
            if name == "UID":
                # Only the leading word, e.g. "event-assignment", never the identifier itself.
                kind = re.match(
                    r"(event-assignment|event-calendar-event|event)(?=[-_]\d)", value
                )
                counts[f"UID kind={kind[1] if kind else 'other'}"] += 1
    return [f"{key}: {number}" for key, number in sorted(counts.items())]


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_ics.py <file.ics>")
        return 2
    raw = Path(sys.argv[1]).read_bytes()
    print(f"bytes: {len(raw)}")
    print("\n".join(shape(raw)))
    try:
        events, cancelled = parse_calendar(raw, "shape-check")
    except ApiError as error:
        print(f"parser: REJECTED {error.code}")
        return 1
    print(f"parser: would store {len(events)}, cancelled {len(cancelled)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
