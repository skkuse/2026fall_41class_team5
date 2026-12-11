from __future__ import annotations

import json
import os
import sqlite3
import threading


class NotificationStore:
    """Persist notification preferences, read markers, and mock push subscriptions."""

    def __init__(self, path: str | None = None):
        self.path = path or os.getenv("CP_DB") or ":memory:"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notification_settings (
                user_id TEXT PRIMARY KEY, offsets TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notification_reads (
                user_id TEXT NOT NULL, notification_id INTEGER NOT NULL, read_at TEXT NOT NULL,
                PRIMARY KEY (user_id, notification_id)
            );
            CREATE TABLE IF NOT EXISTS notification_subscriptions (
                user_id TEXT NOT NULL, subscription_id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT NOT NULL, UNIQUE (user_id, endpoint)
            );
            CREATE TABLE IF NOT EXISTS notification_dispatches (
                user_id TEXT NOT NULL, notification_id INTEGER NOT NULL, dispatched_at TEXT NOT NULL,
                PRIMARY KEY (user_id, notification_id)
            );
            """
        )
        self._conn.commit()

    def offsets(self, user_id: str, default: list[str]) -> list[str]:
        with self._lock:
            row = self._conn.execute("SELECT offsets FROM notification_settings WHERE user_id=?", (user_id,)).fetchone()
        return json.loads(row[0]) if row else list(default)

    def set_offsets(self, user_id: str, offsets: list[str]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO notification_settings(user_id,offsets) VALUES(?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET offsets=excluded.offsets",
                (user_id, json.dumps(offsets)),
            )
            self._conn.commit()

    def read_at(self, user_id: str, notification_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT read_at FROM notification_reads WHERE user_id=? AND notification_id=?",
                (user_id, notification_id),
            ).fetchone()
        return row[0] if row else None

    def mark_read(self, user_id: str, notification_id: int, read_at: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO notification_reads(user_id,notification_id,read_at) VALUES(?,?,?)",
                (user_id, notification_id, read_at),
            )
            self._conn.commit()

    def subscriptions(self, user_id: str) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT subscription_id,endpoint FROM notification_subscriptions "
                "WHERE user_id=? ORDER BY subscription_id",
                (user_id,),
            ).fetchall()
        return [{"id": row[0], "endpoint": row[1]} for row in rows]

    def add_subscription(self, user_id: str, endpoint: str) -> tuple[int, bool]:
        with self._lock:
            row = self._conn.execute(
                "SELECT subscription_id FROM notification_subscriptions WHERE user_id=? AND endpoint=?",
                (user_id, endpoint),
            ).fetchone()
            if row:
                return int(row[0]), False
            cur = self._conn.execute(
                "INSERT INTO notification_subscriptions(user_id,endpoint) VALUES(?,?)",
                (user_id, endpoint),
            )
            self._conn.commit()
            subscription_id = int(cur.lastrowid)
            rows = self._conn.execute(
                "SELECT subscription_id FROM notification_subscriptions WHERE user_id=? ORDER BY subscription_id DESC",
                (user_id,),
            ).fetchall()
            for old in rows[3:]:
                self._conn.execute("DELETE FROM notification_subscriptions WHERE subscription_id=?", (old[0],))
            self._conn.commit()
            return subscription_id, True

    def remove_subscription(self, user_id: str, endpoint: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM notification_subscriptions WHERE user_id=? AND endpoint=?", (user_id, endpoint)
            )
            self._conn.commit()

    def dispatched_at(self, user_id: str, notification_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT dispatched_at FROM notification_dispatches WHERE user_id=? AND notification_id=?",
                (user_id, notification_id),
            ).fetchone()
        return row[0] if row else None

    def mark_dispatched(self, user_id: str, notification_id: int, dispatched_at: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO notification_dispatches(user_id,notification_id,dispatched_at) VALUES(?,?,?)",
                (user_id, notification_id, dispatched_at),
            )
            self._conn.commit()

    def subscribed_users(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT user_id FROM notification_subscriptions ORDER BY user_id"
            ).fetchall()
        return [row[0] for row in rows]
