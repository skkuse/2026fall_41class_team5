"""Staging table specs (SQLite private_data -> PostgreSQL `ingest` schema) + canonical hashing.

The spec is the single list of columns/types shared by the loader and the tests; tests assert it matches
migration 0003 and the SQLite DDL used by tools/ingest. Output is counts and hashes only, never row content.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

# kind: i = integer, f = float, t = text
Column = tuple[str, str]


@dataclass(frozen=True)
class Table:
    db: str  # catalog | reviews | notices  (which private_data/<db>.db)
    name: str
    columns: tuple[Column, ...]
    key: tuple[str, ...]  # primary key columns (also the canonical sort order)
    depends_on: tuple[str, ...] = ()


def _cols(spec: str) -> tuple[Column, ...]:
    return tuple((c.split(":")[0], c.split(":")[1]) for c in spec.split())


TABLES: tuple[Table, ...] = (
    Table("catalog", "courses", _cols("course_code:t name:t source:t"), ("course_code",)),
    Table(
        "catalog",
        "sections",
        _cols(
            "subject_id:t course_code:t code:t section:t name:t professor:t credit:f lecture_id:t source:t "
            "type:t target:t"
        ),
        ("subject_id",),
    ),
    Table(
        "catalog",
        "timeplaces",
        _cols("subject_id:t seq:t day:i day_name:t start:i end:i start_time:t end_time:t place:t source:t"),
        ("subject_id", "seq"),
    ),
    Table("catalog", "categories", _cols("category_id:t category_name:t source:t"), ("category_id",)),
    Table("catalog", "category_subjects", _cols("category_id:t subject_id:t source:t"), ("category_id", "subject_id")),
    Table(
        "reviews",
        "pages",
        _cols(
            "sha256:t parser_version:t parse_status:t lecture_id:t title_name:t avg_rating:f avg_rating_stars:f "
            "n_reviews:i count_multiple_of_20:i parsed_at:t"
        ),
        ("sha256",),
    ),
    Table(
        "reviews",
        "reviews",
        _cols("id:i page_sha256:t idx:i semester_text:t year:i term:t rating:f upvotes:i text:t fingerprint:t"),
        ("id",),
        ("pages",),
    ),
    Table(
        "reviews",
        "files",
        _cols(
            "origin:t sha256:t size:i normalized_path:t grammar:t college_no:i college:t department:t course_name:t "
            "codes:t professor:t lecture_key:t map_status:t map_method:t map_confidence:f map_lecture_id:t "
            "map_candidates:t"
        ),
        ("origin",),
    ),
    Table(
        "notices",
        "notices",
        _cols(
            "id:i source_id:t url:t title:t posted_at:t body:t deadline:t deadline_certain:i content_hash:t "
            "collected_at:t updated_at:t"
        ),
        ("id",),
    ),
    Table("notices", "fetch_state", _cols("url:t etag:t last_modified:t checked_at:t"), ("url",)),
)

BY_NAME = {t.name: t for t in TABLES}


def qcol(name: str) -> str:
    return f'"{name}"'  # quote everything: `end`, `start`, `text` are keyword-ish


def coerce(kind: str, value):
    """Normalise a SQLite value to the PG column type; raises ValueError on a value PG would reject."""
    if value is None:
        return None
    if kind == "i":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value)
        raise ValueError(f"not an integer: {type(value).__name__}")
    if kind == "f":
        return float(value)
    if isinstance(value, bytes):
        raise ValueError("bytes in text column")
    return str(value)


def coerce_row(table: Table, row) -> tuple:
    return tuple(coerce(k, v) for (_, k), v in zip(table.columns, row, strict=False))


def select_sql(table: Table, dialect: str) -> str:
    cols = ", ".join(qcol(c) for c, _ in table.columns)
    rel = table.name if dialect == "sqlite" else f"ingest.{table.name}"
    return f"SELECT {cols} FROM {rel}"  # no ORDER BY: SQLite and PG collate text differently; sorted in Python


def rows_hash(table: Table, rows) -> tuple[int, str]:
    """(row count, sha256) over coerced rows, sorted in Python by primary key (collation independent)."""
    idx = [i for i, (c, _) in enumerate(table.columns) if c in table.key]
    h = hashlib.sha256()
    n = 0
    for row in sorted(rows, key=lambda r: tuple(r[i] for i in idx)):
        h.update(json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        h.update(b"\n")
        n += 1
    return n, h.hexdigest()


def insert_sql(table: Table) -> str:
    cols = ", ".join(qcol(c) for c, _ in table.columns)
    marks = ", ".join(["%s"] * len(table.columns))
    return f"INSERT INTO ingest.{table.name} ({cols}) VALUES ({marks})"
