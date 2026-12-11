from __future__ import annotations

import sqlite3
from pathlib import Path


class CatalogRepository:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)

    def _query(self, sql: str, args: tuple = ()):
        with sqlite3.connect(self.db_path) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(sql, args)]

    def search(
        self,
        *,
        name: str | None = None,
        code: str | None = None,
        professor: str | None = None,
        category: str | None = None,
    ) -> list[dict]:
        clauses, args = [], []
        for col, value in (("s.name", name), ("s.code", code), ("s.professor", professor)):
            if value:
                clauses.append(f"LOWER({col}) LIKE ?")
                args.append(f"%{value.lower()}%")
        if category:
            clauses.append("LOWER(c.category_name) LIKE ?")
            args.append(f"%{category.lower()}%")
        join = (
            " LEFT JOIN category_subjects cs ON cs.subject_id=s.subject_id LEFT JOIN categories c ON c.category_id=cs.category_id"
            if category
            else ""
        )
        where = " AND ".join(clauses) or "1=1"
        return self._query(
            f"SELECT DISTINCT s.* FROM sections s{join} WHERE {where} ORDER BY s.course_code,s.section", tuple(args)
        )

    def sections(self, subject_id: str) -> list[dict]:
        return self._query("SELECT * FROM timeplaces WHERE subject_id=? ORDER BY day,start", (subject_id,))
