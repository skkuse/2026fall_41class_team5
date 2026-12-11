"""private_data/notices.db: idempotent upsert, content hash, conditional-fetch validators. No PII columns."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    posted_at TEXT NOT NULL,
    body TEXT,
    deadline TEXT,
    deadline_certain INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notices_source ON notices(source_id, posted_at);
CREATE TABLE IF NOT EXISTS fetch_state (
    url TEXT PRIMARY KEY, etag TEXT, last_modified TEXT, checked_at TEXT
);
"""


def open_db(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def content_hash(rec: dict) -> str:
    raw = "\x1f".join(str(rec.get(k) or "") for k in ("title", "posted_at", "body"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def upsert(db: sqlite3.Connection, rec: dict, now: str) -> str:
    """Return inserted | updated | unchanged."""
    digest = content_hash(rec)
    row = db.execute("SELECT content_hash FROM notices WHERE url=?", (rec["url"],)).fetchone()
    values = (
        rec["title"],
        rec["posted_at"],
        rec.get("body"),
        rec.get("deadline"),
        int(rec.get("deadline_certain") or 0),
        digest,
    )
    if row is None:
        db.execute(
            "INSERT INTO notices(title,posted_at,body,deadline,deadline_certain,content_hash,"
            "source_id,url,collected_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (*values, rec["source_id"], rec["url"], now, now),
        )
        result = "inserted"
    elif row["content_hash"] == digest:
        return "unchanged"
    else:
        db.execute(
            "UPDATE notices SET title=?,posted_at=?,body=?,deadline=?,deadline_certain=?,"
            "content_hash=?,updated_at=? WHERE url=?",
            (*values, now, rec["url"]),
        )
        result = "updated"
    db.commit()
    return result


def get_state(db: sqlite3.Connection, url: str) -> tuple[str | None, str | None]:
    row = db.execute("SELECT etag,last_modified FROM fetch_state WHERE url=?", (url,)).fetchone()
    return (row["etag"], row["last_modified"]) if row else (None, None)


def set_state(db: sqlite3.Connection, url: str, etag, last_modified, now: str) -> None:
    db.execute(
        "INSERT INTO fetch_state(url,etag,last_modified,checked_at) VALUES(?,?,?,?) "
        "ON CONFLICT(url) DO UPDATE SET etag=excluded.etag,last_modified=excluded.last_modified,"
        "checked_at=excluded.checked_at",
        (url, etag, last_modified, now),
    )
    db.commit()
