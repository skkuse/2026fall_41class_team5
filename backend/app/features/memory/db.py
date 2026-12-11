"""Shared SQLite access for P4 real services (profile, activity, memory). Path from CP_DB.

CP_DB unset -> in-memory database (lost on restart; fine for tests/demo). One connection per path.
FastAPI runs sync endpoints in a thread pool, and one SQLite connection must not run statements from two
threads at once (errors, and rows belonging to another request), so every statement runs and is read
under LOCK. Multi-statement writes still take LOCK themselves.
"""

import os
import sqlite3
import threading

from app.db.connection import open_connection

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY, onboarding_done INTEGER NOT NULL DEFAULT 0, draft TEXT,
  department TEXT, admission_year INTEGER, student_type TEXT, age INTEGER, gender TEXT,
  residence TEXT, commute_minutes INTEGER,
  hobbies TEXT NOT NULL DEFAULT '[]', interests TEXT NOT NULL DEFAULT '[]', goals TEXT NOT NULL DEFAULT '[]',
  goal_text TEXT, notify_offsets TEXT NOT NULL DEFAULT '["D-3","D-1"]', updated_at TEXT
);
CREATE TABLE IF NOT EXISTS club_divisions (user_id TEXT NOT NULL, division TEXT NOT NULL, PRIMARY KEY (user_id, division));
CREATE TABLE IF NOT EXISTS feedback (
  user_id TEXT NOT NULL, activity_id INTEGER NOT NULL, type TEXT NOT NULL, at TEXT NOT NULL,
  seq INTEGER PRIMARY KEY AUTOINCREMENT, UNIQUE (user_id, activity_id, type)
);
CREATE TABLE IF NOT EXISTS pref_events (
  user_id TEXT NOT NULL, activity_id INTEGER NOT NULL, type TEXT NOT NULL, PRIMARY KEY (user_id, activity_id, type)
);
CREATE TABLE IF NOT EXISTS pref_weights (
  user_id TEXT NOT NULL, key TEXT NOT NULL, weight REAL NOT NULL, day TEXT NOT NULL, PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS pref_seed (
  user_id TEXT NOT NULL, key TEXT NOT NULL, amount REAL NOT NULL, day TEXT NOT NULL, PRIMARY KEY (user_id, key)
);
"""

LOCK = threading.RLock()
_conns: dict[str, object] = {}


class _Rows:
    """A finished statement: rows already read, so no other thread can disturb them."""

    def __init__(self, cursor: sqlite3.Cursor):
        self._rows = iter(cursor.fetchall())
        self.rowcount = cursor.rowcount
        self.lastrowid = cursor.lastrowid
        self.description = cursor.description

    def __iter__(self):
        return self._rows

    def fetchone(self):
        return next(self._rows, None)

    def fetchall(self) -> list:
        return list(self._rows)


class _Serialized:
    """The part of sqlite3.Connection the services use, one statement at a time."""

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def execute(self, sql: str, params=()) -> _Rows:
        with LOCK:
            return _Rows(self._connection.execute(sql, params))

    def executemany(self, sql: str, params) -> _Rows:
        with LOCK:
            return _Rows(self._connection.executemany(sql, params))

    def executescript(self, script: str) -> None:
        with LOCK:
            self._connection.executescript(script)

    def commit(self) -> None:
        with LOCK:
            self._connection.commit()

    def rollback(self) -> None:
        with LOCK:
            self._connection.rollback()

    def close(self) -> None:
        with LOCK:
            self._connection.close()


def path() -> str:
    return os.getenv("CP_DB") or ":memory:"


def conn():
    p = path()
    with LOCK:
        if p not in _conns:
            c = open_connection(p)
            if isinstance(c, sqlite3.Connection):  # psycopg connections already serialize themselves
                c = _Serialized(c)
            c.executescript(_SCHEMA)
            _migrate(c)
            _conns[p] = c
        return _conns[p]


_ADDED = {  # columns added after the first release; lets an old CP_DB file keep working
    "age": "INTEGER", "gender": "TEXT", "hobbies": "TEXT NOT NULL DEFAULT '[]'",
    "interests": "TEXT NOT NULL DEFAULT '[]'", "goals": "TEXT NOT NULL DEFAULT '[]'", "goal_text": "TEXT",
}  # fmt: skip


def _migrate(c) -> None:
    if os.getenv("CP_DB_BACKEND", "sqlite").strip().lower() == "postgres":
        return
    have = {r["name"] for r in c.execute("PRAGMA table_info(users)")}
    for col, decl in _ADDED.items():
        if col not in have:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
    c.commit()


def reset() -> None:
    with LOCK:
        for c in _conns.values():
            c.close()
        _conns.clear()
