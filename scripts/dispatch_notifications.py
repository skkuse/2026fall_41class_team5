#!/usr/bin/env python3
"""Run the notification dispatcher once for every user with a push subscription (FR-NOT-06, NFR-PER-14).

    CP_DB=backend/dev.sqlite backend/.venv/bin/python scripts/dispatch_notifications.py
    CP_DB=backend/dev.sqlite backend/.venv/bin/python scripts/dispatch_notifications.py --now 2026-12-11T23:00:00+09:00

Nothing is delivered (DG-2): due notifications are written to the push outbox (CP_PUSH_OUTBOX_DIR, default
backend/.outbox/push/). Between 22:00 and 08:00 KST they are held and go out on the first run from 08:00.
Prints counts only. There is no scheduler yet; run it by hand or from cron.
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import services  # noqa: E402


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--now", help="ISO time with offset, for rehearsals (default: now)"
    )
    args = parser.parse_args(argv[1:])
    if not os.getenv("CP_DB"):
        print(
            "CP_DB must point at the SQLite file used by the API (an in-memory DB has no subscriptions)."
        )
        return 2
    now = datetime.fromisoformat(args.now) if args.now else None
    if now is not None and now.tzinfo is None:
        print("--now needs a UTC offset, e.g. 2026-12-11T23:00:00+09:00")
        return 2
    results = services.get("notification").dispatch_all(now)
    totals = {
        "users": len(results),
        "sent": 0,
        "deferred": 0,
        "notDue": 0,
        "alreadySent": 0,
    }
    resume = None
    for result in results.values():
        counts = result.counts()
        for key in ("sent", "deferred", "notDue", "alreadySent"):
            totals[key] += counts[key]
        resume = resume or counts["resumeAt"]
    print(
        " ".join(f"{key}={value}" for key, value in totals.items())
        + (f" resumeAt={resume}" if resume else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
