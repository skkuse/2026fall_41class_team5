"""Beta-only course search and a per-user draft timetable.

This module exposes catalog fields and review aggregates only; review text is never loaded.
"""

import sqlite3
from typing import Any

from app.contracts.periods import clock
from app.features.reviews import service as reviews
from app.features.timetable import catalog_source
from app.features.timetable.seed import SEED_COURSES


def _synthetic() -> list[dict[str, Any]]:
    days = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금"}
    return [
        {
            "id": c.course_id,
            "code": c.code,
            "name": c.name,
            "professor": c.professor,
            "credits": c.credits,
            "section": c.section,
            "times": [{"day": days.get(d, d), "start": clock(s)[0], "end": clock(e)[1]} for d, s, e in c.schedule],
            "room": c.classroom,
            "irregular": False,
            "addable": True,
            "review": None,
            "graduation": None,
        }
        for c in SEED_COURSES
    ]


def _real() -> list[dict[str, Any]]:
    path = catalog_source.catalog_path()
    if path is None:
        return _synthetic()
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        blocks: dict[str, list[sqlite3.Row]] = {}
        for row in con.execute("SELECT * FROM timeplaces ORDER BY subject_id, seq"):
            blocks.setdefault(str(row["subject_id"]), []).append(row)
        result = []
        for row in con.execute("SELECT * FROM sections ORDER BY course_code, section, subject_id"):
            times = [
                {
                    "day": {0: "월", 1: "화", 2: "수", 3: "목", 4: "금", 5: "토", 6: "일"}.get(b["day"], "?"),
                    "start": b["start_time"],
                    "end": b["end_time"],
                }
                for b in blocks.get(str(row["subject_id"]), [])
            ]
            # Same rule as the solver: real clock times are used as they are (09:00-09:50, 18:00-19:15 ...);
            # only a section without a listed time or with a weekend block cannot go on the Mon-Fri grid.
            irregular = not times or any(t["day"] not in ("월", "화", "수", "목", "금") for t in times)
            review = reviews.stats_for(row["lecture_id"] if "lecture_id" in row.keys() else None)
            result.append(
                {
                    "id": str(row["subject_id"]),
                    "code": row["course_code"],
                    "name": row["name"],
                    "professor": row["professor"],
                    "credits": float(row["credit"] or 0),
                    "section": row["section"] or "",
                    "times": times,
                    "room": next((b["place"] for b in blocks.get(str(row["subject_id"]), []) if b["place"]), None),
                    "irregular": irregular,
                    "addable": not irregular,
                    "review": None
                    if review is None
                    else {"rating": review.get("mean_rating"), "sampleCount": int(review.get("review_count") or 0)},
                    "graduation": None,
                }
            )
        return result
    finally:
        con.close()


class BetaTimetableService:
    def __init__(self) -> None:
        self._items = {item["id"]: item for item in (_real() if catalog_source.available() else _synthetic())}

    @property
    def source(self) -> str:
        return catalog_source.real_source() if catalog_source.available() else catalog_source.SYNTHETIC_SOURCE

    def search(self, query: str, page: int = 1, limit: int = 20) -> dict[str, Any]:
        needle = query.strip().casefold()
        values = [
            x
            for x in self._items.values()
            if not needle
            or any(needle in str(x.get(k) or "").casefold() for k in ("code", "name", "professor", "section"))
        ]
        start = max(0, page - 1) * min(max(limit, 1), 100)
        size = min(max(limit, 1), 100)
        return {
            "items": values[start : start + size],
            "page": page,
            "limit": size,
            "total": len(values),
            "source": self.source,
        }

    def by_ids(self, ids: list[str]) -> dict[str, Any]:
        """Catalog rows (real clock times) for the sections of a generated plan, whose API Slots are periods."""
        return {"items": [self._items[i] for i in ids if i in self._items], "source": self.source}

    def _conn(self):
        from app.features.memory import db

        conn = db.conn()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS beta_timetable_drafts (user_id TEXT NOT NULL, course_id TEXT NOT NULL, PRIMARY KEY(user_id, course_id))"
        )
        conn.commit()
        return conn

    def draft(self, user_id: str) -> dict[str, Any]:
        rows = (
            self._conn()
            .execute("SELECT course_id FROM beta_timetable_drafts WHERE user_id=? ORDER BY course_id", (user_id,))
            .fetchall()
        )
        return {"items": [self._items[r[0]] for r in rows if r[0] in self._items], "source": self.source}

    @staticmethod
    def _overlap(a: dict, b: dict) -> bool:
        return any(
            x["day"] == y["day"] and x["start"] < y["end"] and y["start"] < x["end"]
            for x in a["times"]
            for y in b["times"]
        )

    def add(self, user_id: str, course_id: str) -> dict[str, Any]:
        item = self._items.get(course_id)
        if item is None:
            return {"error": "NOT_FOUND"}
        if not item["addable"]:
            return {"error": "IRREGULAR_TIME"}
        current = self.draft(user_id)["items"]
        if any(self._overlap(item, other) for other in current):
            return {"error": "TIME_CONFLICT"}
        conn = self._conn()
        conn.execute("INSERT OR IGNORE INTO beta_timetable_drafts VALUES (?,?)", (user_id, course_id))
        conn.commit()
        return self.draft(user_id)

    def remove(self, user_id: str, course_id: str) -> dict[str, Any]:
        conn = self._conn()
        conn.execute("DELETE FROM beta_timetable_drafts WHERE user_id=? AND course_id=?", (user_id, course_id))
        conn.commit()
        return self.draft(user_id)
