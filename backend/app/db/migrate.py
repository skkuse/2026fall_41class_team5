"""Plain-SQL migration runner for PostgreSQL (no Alembic). Files: backend/migrations/NNNN_name.sql.

Dry-run by default: lists files (and, with a DSN, which are pending) without changing anything.
`--apply` runs each pending file in its own transaction and records it in `schema_migrations`.
Applied files are immutable: a checksum change is an error (add a new numbered file instead).
Driver: psycopg 3 (`pip install -r requirements-pg.txt`), imported lazily so the demo needs nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
ADVISORY_LOCK_KEY = 7_203_001  # arbitrary constant: serialises concurrent runners

TRACKING_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version TEXT PRIMARY KEY, name TEXT NOT NULL, checksum CHAR(64) NOT NULL, "
    "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
)


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path
    sql: str
    checksum: str


class MigrationError(RuntimeError):
    pass


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    found: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        m = _NAME.match(path.name)
        if not m:
            raise MigrationError(f"bad migration file name: {path.name} (want NNNN_snake_name.sql)")
        sql = path.read_text(encoding="utf-8")
        found.append(Migration(m.group(1), m.group(2), path, sql, hashlib.sha256(sql.encode()).hexdigest()))
    versions = [m.version for m in found]
    if len(set(versions)) != len(versions):
        raise MigrationError("duplicate migration version")
    if versions != [f"{i:04d}" for i in range(1, len(versions) + 1)]:
        raise MigrationError(f"migration versions must be contiguous from 0001, got {versions}")
    return found


def connect(dsn: str):
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise MigrationError("psycopg is not installed: pip install -r backend/requirements-pg.txt") from exc
    return psycopg.connect(dsn)


def applied(conn) -> dict[str, str]:
    """version -> checksum; empty when the tracking table does not exist yet."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('schema_migrations')")
        if cur.fetchone()[0] is None:
            conn.rollback()
            return {}
        cur.execute("SELECT version, checksum FROM schema_migrations")
        rows = {v: c.strip() for v, c in cur.fetchall()}
    conn.rollback()
    return rows


def pending(migrations: list[Migration], done: dict[str, str]) -> list[Migration]:
    for m in migrations:
        if m.version in done and done[m.version] != m.checksum:
            raise MigrationError(f"{m.path.name} was modified after being applied (checksum mismatch)")
    known = {m.version for m in migrations}
    if set(done) - known:
        raise MigrationError(f"database has migrations unknown to this checkout: {sorted(set(done) - known)}")
    return [m for m in migrations if m.version not in done]


def apply(conn, migrations: list[Migration]) -> list[str]:
    """Apply pending migrations, one transaction each. Returns applied file names."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (ADVISORY_LOCK_KEY,))
    ran: list[str] = []
    try:
        with conn.cursor() as cur:
            cur.execute(TRACKING_DDL)
        conn.commit()
        for m in pending(migrations, applied(conn)):
            try:
                with conn.cursor() as cur:
                    cur.execute(m.sql)
                    cur.execute(
                        "INSERT INTO schema_migrations(version, name, checksum) VALUES (%s,%s,%s)",
                        (m.version, m.name, m.checksum),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            ran.append(m.path.name)
    finally:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (ADVISORY_LOCK_KEY,))
        conn.commit()
    return ran


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dsn", help="PostgreSQL DSN (default: env CP_PG_DSN)")
    ap.add_argument("--apply", action="store_true", help="really apply (default is a dry run)")
    args = ap.parse_args(argv)
    import os

    dsn = args.dsn or os.getenv("CP_PG_DSN")
    migrations = discover()
    if not dsn:
        for m in migrations:
            print(f"{m.path.name}  sha256={m.checksum[:12]}")
        print("dry-run: no DSN, nothing checked against a database")
        return 0
    conn = connect(dsn)
    try:
        if not args.apply:
            todo = pending(migrations, applied(conn))
            print("dry-run, pending:", [m.path.name for m in todo] or "none")
            return 0
        ran = apply(conn, migrations)
        print("applied:", ran or "nothing to do")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
