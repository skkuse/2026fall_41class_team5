#!/usr/bin/env python3
"""Load private_data SQLite databases into the PostgreSQL `ingest` staging schema (migration 0003).

Default is a DRY RUN: reads SQLite, validates/coerces every row, prints per-table row counts + content hashes.
Nothing is written anywhere and no PostgreSQL connection is made unless --dsn/CP_PG_DSN is given
(then it only reads, to compare). `--apply` replaces each staging table inside ONE transaction and then
verifies counts + hashes against SQLite; any mismatch rolls the transaction back. Re-running is idempotent.
Output is counts/hashes only, never row content (private data).

  python scripts/pg/load_from_sqlite.py                       # dry run, offline
  CP_PG_DSN=postgresql://... python scripts/pg/load_from_sqlite.py --apply
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import staging  # noqa: E402
from app.db.staging import Table  # noqa: E402


def read_sqlite(path: Path, table: Table) -> list[tuple]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table.name})")}
        missing = [c for c, _ in table.columns if c not in have]
        if missing:
            raise SystemExit(f"{path.name}:{table.name} is missing columns {missing}")
        out = []
        for i, row in enumerate(con.execute(staging.select_sql(table, "sqlite")), 1):
            try:
                out.append(staging.coerce_row(table, row))
            except ValueError as exc:
                raise SystemExit(f"{path.name}:{table.name} row {i}: {exc}") from None
        return out
    finally:
        con.close()


def pg_rows(conn, table: Table) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(staging.select_sql(table, "postgres"))
        return [staging.coerce_row(table, r) for r in cur.fetchall()]


def load_table(conn, table: Table, rows: list[tuple]) -> None:
    with conn.cursor() as cur:
        if rows:
            cur.executemany(staging.insert_sql(table), rows)


def clear_table(conn, table: Table) -> None:
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM ingest.{table.name}")


def run(
    paths: dict[str, Path],
    dsn: str | None,
    apply: bool,
    only: set[str] | None,
    connect=None,
) -> int:
    tables = [t for t in staging.TABLES if not only or t.name in only]
    data: dict[str, tuple[int, str]] = {}
    rows_by_table: dict[str, list[tuple]] = {}
    for t in tables:
        path = paths[t.db]
        if not path.exists():
            print(f"SKIP  {t.db}.{t.name:<18} {path.name} not found")
            continue
        rows_by_table[t.name] = read_sqlite(path, t)
        data[t.name] = staging.rows_hash(t, rows_by_table[t.name])
        n, h = data[t.name]
        print(f"SQLITE {t.db}.{t.name:<18} rows={n:<7} sha256={h[:16]}")
    if not apply and not dsn:
        print("dry-run: SQLite read + validated only (no PostgreSQL connection)")
        return 0
    if not dsn:
        print("--apply needs --dsn or CP_PG_DSN", file=sys.stderr)
        return 2
    conn = (connect or _connect)(dsn)
    bad = 0
    try:
        if apply:
            # Clear children first to satisfy staging foreign keys, then insert parents first.
            for t in reversed(tables):
                if t.name in rows_by_table:
                    clear_table(conn, t)
            for t in tables:  # spec order already puts parents before children
                if t.name in rows_by_table:
                    load_table(conn, t, rows_by_table[t.name])
        for t in tables:
            if t.name not in data:
                continue
            got = staging.rows_hash(t, pg_rows(conn, t))
            ok = got == data[t.name]
            bad += not ok
            print(
                f"PG     {t.db}.{t.name:<18} rows={got[0]:<7} sha256={got[1][:16]} {'OK' if ok else 'MISMATCH'}"
            )
        if apply and bad:
            conn.rollback()
            print(
                "verification FAILED: rolled back, PostgreSQL unchanged",
                file=sys.stderr,
            )
            return 1
        if apply:
            conn.commit()
            print("applied + verified")
        else:
            conn.rollback()
            print(
                "dry-run compare only" + ("" if not bad else f": {bad} table(s) differ")
            )
    finally:
        conn.close()
    return 0 if not (bad and not apply) else 1


def _connect(dsn: str):
    try:
        import psycopg
    except ImportError:
        raise SystemExit(
            "psycopg missing: pip install -r backend/requirements-pg.txt"
        ) from None
    return psycopg.connect(dsn)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    pd = ROOT / "private_data"
    for name in ("catalog", "reviews", "notices"):
        ap.add_argument(f"--{name}", type=Path, default=pd / f"{name}.db")
    ap.add_argument("--dsn", default=os.getenv("CP_PG_DSN"))
    ap.add_argument(
        "--apply", action="store_true", help="write to PostgreSQL (default: dry run)"
    )
    ap.add_argument("--only", help="comma-separated table names")
    a = ap.parse_args(argv)
    only = set(a.only.split(",")) if a.only else None
    return run(
        {"catalog": a.catalog, "reviews": a.reviews, "notices": a.notices},
        a.dsn,
        a.apply,
        only,
    )


if __name__ == "__main__":
    sys.exit(main())
