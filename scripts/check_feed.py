#!/usr/bin/env python3
"""One GET of your own calendar feed in a fresh session (no cookies, no redirects). Prints shapes and counts only.

    backend/.venv/bin/python scripts/check_feed.py <file holding the feed URL> [--compare <earlier .ics>]

The URL is a secret: it is read from a file, never taken as an argument and never printed. Nothing is stored.
A 403/429/503 means stop: do not run it again against that host.
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.campus_life.ics import MAX_BYTES, parse_calendar
from app.errors import ApiError

HOSTS = {"canvas.skku.edu", "icampus.skku.edu"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect (usually to a login page) is reported, not followed


def allowed(url: str, local: bool) -> bool:
    parts = urlsplit(url)
    if local and parts.hostname == "127.0.0.1":
        return True
    return parts.scheme == "https" and parts.hostname in HOSTS


def events(raw: bytes) -> dict[str, tuple]:
    parsed, _ = parse_calendar(raw, "feed-check")
    return {e.external_id: (e.start_at, e.due_at, e.title) for e in parsed}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("url_file", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument(
        "--allow-local",
        action="store_true",
        help="testing only: allow http://127.0.0.1",
    )
    args = parser.parse_args()
    try:
        url = args.url_file.read_text(encoding="utf-8").strip()
        url = (
            "https://" + url[len("webcal://") :] if url.startswith("webcal://") else url
        )
        if not allowed(url, args.allow_local):
            print("refused: not an https URL on an iCampus host")
            return 2
        request = urllib.request.Request(
            url, headers={"User-Agent": "calendar-check", "Accept": "text/calendar"}
        )
        try:
            with urllib.request.build_opener(NoRedirect).open(
                request, timeout=20
            ) as response:
                status, headers, body = (
                    response.status,
                    response.headers,
                    response.read(MAX_BYTES + 1),
                )
        except urllib.error.HTTPError as error:
            print(
                f"status {error.code}: not readable without a session"
                + (" — STOP, do not retry" * (error.code in (403, 429, 503)))
            )
            return 1
        is_calendar = body.lstrip(b"\xef\xbb\xbf \r\n").startswith(b"BEGIN:VCALENDAR")
        print(
            f"status {status}; content-type {headers.get_content_type()}; bytes {len(body)}; iCalendar: {is_calendar}"
        )
        print(
            f"server set a cookie: {'Set-Cookie' in headers}; ETag: {'ETag' in headers}; "
            f"Last-Modified: {'Last-Modified' in headers}; Cache-Control present: {'Cache-Control' in headers}"
        )
        if not is_calendar:
            return 1
        now = events(body)
        print(f"events {len(now)}")
        if args.compare:
            before = events(args.compare.read_bytes())
            changed = sum(
                1 for key in now.keys() & before.keys() if now[key] != before[key]
            )
            print(
                f"against earlier file: added {len(now.keys() - before.keys())}, "
                f"gone {len(before.keys() - now.keys())}, changed {changed}"
            )
        return 0
    except ApiError as error:
        print(f"parser: REJECTED {error.code}")
    except (
        Exception
    ) as error:  # messages could contain the URL, so only the type is shown
        print(f"failed: {type(error).__name__}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
