"""Crawl allowed sources into private_data/notices.db.

Usage: backend/.venv/bin/python -m tools.crawl.run --source-id src_xxx [--limit 20] [--budget 25]
Only sources whose registry robots_status == "allowed" (with evidence) are fetched.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.features.collect.deadline import extract_deadline  # noqa: E402
from tools.crawl import USER_AGENT, fetch, parse, robots, store  # noqa: E402

KST = timezone(timedelta(hours=9))
REGISTRY = ROOT / "backend/config/registry/sources.json"
DB_PATH = ROOT / "private_data/notices.db"


def path_allowed(robots_body: str, url: str) -> bool:
    parts = urlsplit(url)
    return robots.is_allowed(robots_body, USER_AGENT, parts.path + (f"?{parts.query}" if parts.query else ""))


def _detail(item, fetcher, db, now) -> tuple[dict | None, str]:
    etag, lm = store.get_state(db, item.url)
    resp = fetcher.get(item.url, etag=etag, last_modified=lm)
    if resp.status == 304:
        return None, "not_modified"
    if resp.status != 200:
        return None, "failed"
    store.set_state(db, item.url, resp.etag, resp.last_modified, now)
    body = parse.parse_detail(resp.body.decode("utf-8", errors="replace"))
    return {"body": body}, "ok" if body else "failed"


def crawl_source(src: dict, fetcher, db, limit: int, now: str, robots_body: str | None = None) -> dict:
    res = {
        "source_id": src["source_id"],
        "inserted": 0,
        "updated": 0,
        "unchanged": 0,
        "list_failures": 0,
        "detail_failures": 0,
        "not_modified": 0,
        "skipped": None,
    }
    status = src.get("robots_status")
    if status != "allowed":
        res["skipped"] = f"robots_status={status}"
        return res
    if robots_body is not None and not path_allowed(robots_body, src["url"]):
        res["skipped"] = "robots_path_disallowed"
        return res
    list_url = src["url"]
    etag, lm = store.get_state(db, list_url)
    resp = fetcher.get(list_url, etag=etag, last_modified=lm)
    if resp.status == 304:
        res["skipped"] = "list_not_modified"
        return res
    if resp.status != 200:
        res["skipped"] = f"list_http_{resp.status}"
        return res
    store.set_state(db, list_url, resp.etag, resp.last_modified, now)
    items, res["list_failures"] = parse.parse_list(resp.body.decode("utf-8", errors="replace"), list_url)
    for item in items[:limit]:
        existing = db.execute("SELECT body FROM notices WHERE url=?", (item.url,)).fetchone()
        try:
            detail, outcome = _detail(item, fetcher, db, now)
        except (fetch.Stopped, fetch.BudgetExceeded) as err:
            res["stopped"] = str(err)
            break
        if outcome == "not_modified":
            res["not_modified"] += 1
            continue
        body = detail["body"] if detail else None
        if outcome == "failed":
            res["detail_failures"] += 1
            if existing and existing["body"]:
                continue  # keep the earlier good text; never overwrite with nothing
        deadline, certain = extract_deadline(item.title, body or "", item.posted_at)
        rec = {
            "source_id": src["source_id"],
            "url": item.url,
            "title": item.title,
            "posted_at": item.posted_at.isoformat(),
            "body": body,
            "deadline": deadline.isoformat() if deadline else None,
            "deadline_certain": int(certain),
        }
        res[store.upsert(db, rec, now)] += 1
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-id", action="append", required=True)
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--budget", type=int, default=50)
    ap.add_argument("--db", type=Path, default=DB_PATH)
    a = ap.parse_args(argv)
    registry = {s["source_id"]: s for s in json.loads(REGISTRY.read_text(encoding="utf-8"))["sources"]}
    fetcher = fetch.PoliteFetcher(budget=a.budget)
    db = store.open_db(a.db)
    now = datetime.now(KST).isoformat(timespec="seconds")
    out = []
    for sid in a.source_id:
        src = registry[sid]
        body = (src.get("robots_evidence") or {}).get("robots_txt")
        out.append(crawl_source(src, fetcher, db, min(a.limit, 20), now, robots_body=body))
        if fetcher.stopped:
            break
    print(json.dumps({"results": out, "requests": fetcher.requests, "stopped": fetcher.stopped}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
