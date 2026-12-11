"""SQLite tables for auth (CP_DB). Own connection + lock; table names are prefixed `auth_`.

Only hashes are stored: password (scrypt), session token (SHA-256), email code (HMAC). The user's email is kept
once, normalised, because SDD 6.8 returns it and the mail goes there. Codes and throttles use an HMAC email key.
"""

import os
import secrets
import sqlite3
import threading

_SCHEMA = """
CREATE TABLE IF NOT EXISTS auth_meta (k TEXT PRIMARY KEY, v BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS auth_users (
  user_id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, pw_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student','admin')), created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
  token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, device TEXT, created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL, revoked_at INTEGER
);
CREATE INDEX IF NOT EXISTS auth_sessions_user ON auth_sessions (user_id);
CREATE TABLE IF NOT EXISTS auth_codes (
  email_key TEXT NOT NULL, purpose TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at INTEGER NOT NULL,
  resend_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, dead INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (email_key, purpose)
);
CREATE TABLE IF NOT EXISTS auth_throttle (
  key TEXT PRIMARY KEY, count INTEGER NOT NULL, window_start INTEGER NOT NULL, locked_until INTEGER
);
"""


class AuthStore:
    def __init__(self, path: str) -> None:
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    def secret(self) -> bytes:
        """Server-side pepper for HMACs. CP_AUTH_SECRET wins; else a random key persisted next to the data."""
        env = os.getenv("CP_AUTH_SECRET")
        if env:
            return env.encode()
        with self.lock:
            row = self.conn.execute("SELECT v FROM auth_meta WHERE k='secret'").fetchone()
            if row:
                return bytes(row["v"])
            value = secrets.token_bytes(32)
            self.conn.execute("INSERT INTO auth_meta (k, v) VALUES ('secret', ?)", (value,))
            self.conn.commit()
            return value


_stores: dict[str, AuthStore] = {}
_guard = threading.Lock()


def get_store() -> AuthStore:
    path = os.getenv("CP_DB") or ":memory:"
    with _guard:
        if path not in _stores:
            _stores[path] = AuthStore(path)
        return _stores[path]


def reset_connections() -> None:
    with _guard:
        for s in _stores.values():
            s.conn.close()
        _stores.clear()
