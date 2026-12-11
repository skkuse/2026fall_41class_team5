#!/usr/bin/env python3
"""Import a user-provided ICS into the local beta SQLite database (no network)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.campus_life.service import CampusLifeService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--user", default="demo-user", help="local beta user id")
    args = parser.parse_args()
    if args.path.suffix.lower() != ".ics":
        parser.error("path must end in .ics")
    count, removed = CampusLifeService().import_ics(args.user, args.path.read_bytes())
    print(
        f"imported={count} removed={removed} source=user-imported ICS user={args.user}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
