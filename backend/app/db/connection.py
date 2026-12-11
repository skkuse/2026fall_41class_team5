"""Connection seam for the shared application database.

Only the shared P4 database uses this adapter today.  Other feature stores
still require migration work and intentionally remain SQLite-only.
"""

from __future__ import annotations

from typing import Any

from . import config
from .sql import postgres_ddl, postgres_sql, split_script


class PostgresConnection:
    """Expose the small sqlite3-like surface used by the shared DB module."""

    def __init__(self, dsn: str):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("psycopg is required for CP_DB_BACKEND=postgres") from exc
        self._conn = psycopg.connect(dsn, row_factory=dict_row)

    def execute(self, sql: str, params: Any = ()):
        return self._conn.execute(postgres_sql(sql), params)

    def executemany(self, sql: str, params):
        with self._conn.cursor() as cursor:
            return cursor.executemany(postgres_sql(sql), params)

    def executescript(self, script: str):
        for statement in split_script(postgres_ddl(script)):
            self.execute(statement)
        return self

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def open_connection(path: str):
    """Open SQLite by default, or the opt-in PostgreSQL application DSN."""
    if config.backend() == config.POSTGRES:
        dsn = config.pg_dsn()
        if not dsn:
            raise RuntimeError("CP_DB_BACKEND=postgres requires CP_PG_DSN")
        return PostgresConnection(dsn)

    import sqlite3

    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection
