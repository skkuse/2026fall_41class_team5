#!/usr/bin/env python3
"""Check that each candidate notice's source page is reachable and states the same title and date.

`--body ID [ID ...]`: also check notices whose title has no date: the page must state the title and the deadline
the app re-reads from the body (RealNotice.deadline); recorded with method "title+body-date" and kept on later runs.

Read-only GET of official pages, robots.txt respected, 1 s between requests, stops on 403/429/503.
Writes a local JSON next to the notices DB (never committed). The notices DB is not modified.
"""

import html
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.campus_life.notices import (
    BODY_METHOD,
    candidates,
    load_verification,
    verification_path,
)  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402
from app.campus_life.provider import KST  # noqa: E402

AGENT = "campus-pilot-student-project"


def get(url: str) -> tuple[int, str]:
    try:
        with urlopen(
            Request(url, headers={"User-Agent": AGENT}), timeout=20
        ) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except HTTPError as exc:
        return exc.code, ""
    except URLError:
        return 0, ""


def squash(text: str) -> str:
    return re.sub(
        r"\s+", "", html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text)))
    )


def _date_forms(iso: str) -> list[str]:
    m, d = int(iso[5:7]), int(iso[8:10])
    return [
        f"{m}.{d}",
        f"{m}.{iso[8:10]}",
        f"{iso[5:7]}.{iso[8:10]}",
        f"{m}월{d}일",
        iso,
    ]


def _body_items(ids: list[int]) -> list[dict]:
    store = NoticeStore()
    out = []
    for ident in ids:
        n = store.get(ident)
        if n is not None and n.deadline:
            out.append(
                {
                    "id": n.id,
                    "category": "body",
                    "title": n.title,
                    "url": n.url,
                    "deadline": n.deadline,
                    "body": True,
                }
            )
    return out


def main() -> int:
    args = sys.argv[1:]
    body_ids = (
        [int(x) for x in args[args.index("--body") + 1 :]] if "--body" in args else []
    )
    robots: dict[str, RobotFileParser] = {}
    results: dict[str, dict] = {
        url: rec
        for url, rec in load_verification().items()
        if rec.get("method") == BODY_METHOD
    }  # earlier body checks stay
    for item in [*candidates(datetime.now(KST)), *_body_items(body_ids)]:
        url = item["url"]
        host = urlsplit(url).hostname or ""
        if host not in robots:
            status, body = get(f"https://{host}/robots.txt")
            if status != 200:
                print(f"STOP: robots.txt {host} status {status}")
                return 1
            robots[host] = RobotFileParser()
            robots[host].parse(body.splitlines())
        if not robots[host].can_fetch(AGENT, url):
            print(f"skip (robots) {item['id']}")
            continue
        time.sleep(1)
        status, body = get(url)
        if status in (403, 429, 503):
            print(f"STOP: {host} returned {status}")
            break
        # The page must repeat the title (which carries the closing date).
        page = squash(body)
        ok = status == 200 and squash(item["title"]) in page
        if item.get("body"):
            ok = ok and any(form in page for form in _date_forms(item["deadline"]))
        results[url] = {
            "ok": ok,
            "status": status,
            "deadline": item["deadline"],
            "checkedAt": datetime.now(KST).isoformat(timespec="seconds"),
            **({"method": BODY_METHOD} if item.get("body") else {}),
        }
        print(
            f"{'OK ' if ok else 'NO '} {status} {item['category']:11} {item['deadline'][:16]} {item['title']}"
        )
    verification_path().write_text(
        json.dumps({"notices": results}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"verified {sum(r['ok'] for r in results.values())}/{len(results)} -> {verification_path().name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
