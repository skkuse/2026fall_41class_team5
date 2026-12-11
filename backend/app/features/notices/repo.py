"""Read-only adapter over notices.db. Opens the DB with mode=ro: the app can never write crawl data.

Consumers (briefing Today's Pick, agent corpus) call this; when the DB is absent they get no
rows and keep using their synthetic fixtures. Nothing is invented: missing summary/deadline stay None.

Deadlines (issue #1): the crawler's stored `deadline` column holds what the extractor of that day read, and an
unchanged notice is never rewritten, so old rows keep old mistakes. Every reader (home, chat, pins) must show the
same date, so `deadline` here is re-read from the title and body with `extract_deadline` for today, the rule home
uses (`briefing.real_notices.notice_deadline`); the stored column is ignored.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.fakes.state import today as clock_today
from app.features.collect.deadline import extract_deadline

REAL_PREFIX = "real:"
REAL_ID_OFFSET = 7_000_000  # briefing ids for real notices never collide with seeded 55xx/56xx
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def default_path() -> Path:
    return Path(os.getenv("CP_NOTICES_DB") or Path(__file__).resolve().parents[4] / "private_data" / "notices.db")


@dataclass(frozen=True)
class RealNotice:
    id: int
    source_id: str
    title: str
    url: str
    posted_at: str
    deadline: str | None
    deadline_certain: bool
    excerpt: str | None
    alternative_urls: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return f"{REAL_PREFIX}{self.source_id}"

    @property
    def briefing_id(self) -> int:
        return REAL_ID_OFFSET + self.id

    def citation(self) -> dict:
        return {
            "title": self.title,
            "source_url": self.url,
            "alternative_urls": list(self.alternative_urls),
            "date": self.posted_at,
            "label": self.label,
        }


def _deadline(row: sqlite3.Row, day: date) -> tuple[str | None, bool]:
    try:
        value, certain = extract_deadline(row["title"], row["body"] or "", row["posted_at"], day)
    except ValueError:  # unparsable posted_at
        return None, False
    return (value.isoformat(), certain) if value else (None, False)


def _excerpt(body: str | None, n: int = 160) -> str | None:
    if not body:
        return None
    text = _EMAIL.sub("[email]", re.sub(r"\s+", " ", body)).strip()
    return text[:n] if text else None


class NoticeStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else default_path()

    def available(self) -> bool:
        return self.path.is_file()

    @staticmethod
    def _dedupe_key(row: sqlite3.Row) -> str:
        content_hash = row["content_hash"]
        if content_hash:
            return f"hash:{content_hash}"
        parsed = parse_qs(urlsplit(row["url"]).query)
        article_no = (parsed.get("articleNo") or [""])[0]
        title = "".join(row["title"].split()).casefold()
        return f"article:{article_no}:{title}:{row['posted_at']}"

    def _rows(self, sql: str, args: tuple = (), limit: int | None = None) -> list[RealNotice]:
        if not self.available():
            return []
        try:
            db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
            db.row_factory = sqlite3.Row
            try:
                rows = db.execute(sql, args).fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            return []
        grouped: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            key = self._dedupe_key(row)
            grouped.setdefault(key, []).append(row)

        unique_rows = []
        for group in grouped.values():
            primary = min(group, key=lambda row: row["id"])
            alternatives = [row["url"] for row in group if row["url"] != primary["url"]]
            unique_rows.append((primary, alternatives))
        unique_rows.sort(key=lambda item: (item[0]["posted_at"], item[0]["id"]), reverse=True)
        day = clock_today()
        notices = [
            RealNotice(
                row["id"],
                row["source_id"],
                row["title"],
                row["url"],
                row["posted_at"],
                *_deadline(row, day),
                _excerpt(row["body"]),
                tuple(alternatives),
            )
            for row, alternatives in unique_rows
        ]
        return notices[:limit] if limit is not None else notices

    def recent(self, limit: int = 20) -> list[RealNotice]:
        return self._rows("SELECT * FROM notices ORDER BY posted_at DESC, id DESC", limit=limit)

    def get(self, notice_id: int) -> RealNotice | None:
        rows = self._rows("SELECT * FROM notices WHERE id=?", (notice_id,), limit=1)
        return rows[0] if rows else None

    def by_url(self, url: str) -> RealNotice | None:
        """The notice a chat answer cited (its source link), for pinning the same card the home shows."""
        rows = self._rows("SELECT * FROM notices WHERE url=? ORDER BY id", (url,), limit=1)
        return rows[0] if rows else None

    def search(self, query: str, limit: int = 5) -> list[RealNotice]:
        """Keyword (all terms, title or body) retrieval; empty query => nothing (no fabricated hits)."""
        terms = [t for t in re.split(r"\s+", query.strip()) if len(t) >= 2]
        if not terms:
            return []
        clause = " AND ".join("(title LIKE ? OR COALESCE(body,'') LIKE ?)" for _ in terms)
        args: list = []
        for t in terms:
            args += [f"%{t}%", f"%{t}%"]
        return self._rows(f"SELECT * FROM notices WHERE {clause} ORDER BY posted_at DESC", tuple(args), limit=limit)

    def counts_by_source(self) -> dict[str, int]:
        if not self.available():
            return {}
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        try:
            return dict(db.execute("SELECT source_id, COUNT(*) FROM notices GROUP BY 1"))
        finally:
            db.close()

    def briefing_rows(self, limit: int = 20) -> list[dict]:
        """Rows shaped like the briefing notices table. summary is an extract of the real text or ''."""
        return [
            {
                "briefing_id": n.briefing_id,
                "title": n.title,
                "summary": n.excerpt or "",
                "source_url": n.url,
                "deadline": n.deadline,
                "deadline_certain": int(n.deadline_certain),
                "label": n.label,
            }
            for n in self.recent(limit)
        ]
