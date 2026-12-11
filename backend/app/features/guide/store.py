"""SQLite persistence for checklist state (per user). DB path comes from CP_DB (default: in-memory)."""

import sqlite3
import threading


class ChecklistStore:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS guide_checklist ("
            "user_id TEXT NOT NULL, item_id INTEGER NOT NULL, done INTEGER NOT NULL, changed_at TEXT NOT NULL,"
            "PRIMARY KEY (user_id, item_id))"
        )
        self.conn.commit()

    def states(self, user_id: str) -> dict[int, tuple[bool, str]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT item_id, done, changed_at FROM guide_checklist WHERE user_id=?", (user_id,)
            ).fetchall()
        return {i: (bool(d), c) for i, d, c in rows}

    def set(self, user_id: str, item_id: int, done: bool, changed_at: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO guide_checklist (user_id, item_id, done, changed_at) VALUES (?,?,?,?) "
                "ON CONFLICT(user_id, item_id) DO UPDATE SET done=excluded.done, changed_at=excluded.changed_at",
                (user_id, item_id, int(done), changed_at),
            )
            self.conn.commit()
