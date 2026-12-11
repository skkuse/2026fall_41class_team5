"""chat_logs persistence (SQLite, CP_DB). Stores only user_id (opaque), session, question, answer, outcome.

History (beta): `chat_sessions` names each (user, session) conversation. Every read and write takes the user id, so
one user can never list, read, rename or delete another user's conversation. A turn whose stream never reached
`done`/`error` is stored as `interrupted` (partial text kept, never shown as a finished answer); asking the same
question again in that session replaces it instead of adding a duplicate.
"""

import json
import sqlite3
import threading
from datetime import datetime, timezone

TITLE_MAX = 40
UNFINISHED = (None, "interrupted", "error")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_title(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1] + "…"


class ChatLogStore:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS chat_logs ("
            "chat_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, session_id TEXT NOT NULL,"
            "question TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', status TEXT, sources TEXT NOT NULL DEFAULT '[]',"
            "deadline TEXT, rating TEXT, created_at TEXT NOT NULL)"
        )
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(chat_logs)")}
        for name, ddl in (("department", "TEXT"), ("deadline_notice_id", "INTEGER")):
            if name not in cols:  # older databases keep working; the new columns start empty
                self.conn.execute(f"ALTER TABLE chat_logs ADD COLUMN {name} {ddl}")
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS chat_sessions (user_id TEXT NOT NULL, session_id TEXT NOT NULL,"
            "title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,"
            "PRIMARY KEY (user_id, session_id))"
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS chat_logs_user_session ON chat_logs (user_id, session_id)")
        # Conversations logged before history existed get a session row (title = their first question).
        self.conn.execute(
            "INSERT OR IGNORE INTO chat_sessions (user_id, session_id, title, created_at, updated_at) "
            "SELECT l.user_id, l.session_id, substr(l.question, 1, ?), MIN(l.created_at), MAX(l.created_at) "
            "FROM chat_logs l GROUP BY l.user_id, l.session_id",
            (TITLE_MAX,),
        )
        self.conn.commit()

    def create(self, user_id: str, session_id: str, question: str) -> int:
        now = _now()
        with self._lock:
            # A retry of a turn that never finished replaces it, so the conversation shows the question once.
            self.conn.execute(
                "DELETE FROM chat_logs WHERE user_id=? AND session_id=? AND question=? "
                "AND (status IS NULL OR status IN ('interrupted','error')) AND chat_id = ("
                "SELECT MAX(chat_id) FROM chat_logs WHERE user_id=? AND session_id=?)",
                (user_id, session_id, question, user_id, session_id),
            )
            cur = self.conn.execute(
                "INSERT INTO chat_logs (user_id, session_id, question, created_at) VALUES (?,?,?,?)",
                (user_id, session_id, question, now),
            )
            self.conn.execute(
                "INSERT INTO chat_sessions (user_id, session_id, title, created_at, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT (user_id, session_id) DO UPDATE SET updated_at=excluded.updated_at",
                (user_id, session_id, default_title(question), now, now),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def finish(
        self,
        chat_id: int,
        answer: str,
        status: str,
        sources: list[dict],
        deadline: str | None,
        department: dict | None = None,
        deadline_notice_id: int | None = None,
    ) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE chat_logs SET answer=?, status=?, sources=?, deadline=?, department=?, deadline_notice_id=? "
                "WHERE chat_id=?",
                (
                    answer,
                    status,
                    json.dumps(sources, ensure_ascii=False),
                    deadline,
                    json.dumps(department, ensure_ascii=False) if department else None,
                    deadline_notice_id,
                    chat_id,
                ),
            )
            self.conn.commit()

    def set_status(self, chat_id: int, status: str, answer: str = "") -> None:
        with self._lock:
            self.conn.execute("UPDATE chat_logs SET status=?, answer=? WHERE chat_id=?", (status, answer, chat_id))
            self.conn.commit()

    def interrupt(self, chat_id: int, partial: str) -> None:
        """The stream closed before done/error (client left, connection dropped): keep what was shown, unfinished."""
        with self._lock:
            self.conn.execute(
                "UPDATE chat_logs SET status='interrupted', answer=? WHERE chat_id=? AND status IS NULL",
                (partial, chat_id),
            )
            self.conn.commit()

    def get(self, chat_id: int) -> dict | None:
        with self._lock:
            cur = self.conn.execute("SELECT * FROM chat_logs WHERE chat_id=?", (chat_id,))
            row = cur.fetchone()
            if row is None:
                return None
            data = dict(zip([d[0] for d in cur.description], row, strict=True))
        data["sources"] = json.loads(data["sources"])
        return data

    def rate(self, chat_id: int, rating: str) -> None:
        with self._lock:
            self.conn.execute("UPDATE chat_logs SET rating=? WHERE chat_id=?", (rating, chat_id))
            self.conn.commit()

    # ---- history (always scoped to one user) ----
    def sessions(self, user_id: str, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT s.session_id, s.title, s.created_at, s.updated_at, COUNT(l.chat_id) "
                "FROM chat_sessions s JOIN chat_logs l ON l.user_id=s.user_id AND l.session_id=s.session_id "
                "WHERE s.user_id=? GROUP BY s.session_id ORDER BY s.updated_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [{"sessionId": r[0], "title": r[1], "createdAt": r[2], "updatedAt": r[3], "turns": r[4]} for r in rows]

    def session(self, user_id: str, session_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT title, created_at, updated_at FROM chat_sessions WHERE user_id=? AND session_id=?",
                (user_id, session_id),
            ).fetchone()
            if row is None:
                return None
            cur = self.conn.execute(
                "SELECT chat_id, question, answer, status, sources, deadline, rating, created_at, department, "
                "deadline_notice_id FROM chat_logs WHERE user_id=? AND session_id=? ORDER BY chat_id",
                (user_id, session_id),
            )
            logs = cur.fetchall()
        turns = [
            {
                "chatId": c[0],
                "question": c[1],
                "answer": c[2],
                "status": c[3] if c[3] in ("answered", "held", "out_of_scope", "error") else "interrupted",
                "sources": json.loads(c[4]),
                "deadline": c[5],
                "rating": c[6],
                "createdAt": c[7],
                "department": json.loads(c[8]) if c[8] else None,
                "deadlineNoticeId": c[9],
            }
            for c in logs
        ]
        return {"sessionId": session_id, "title": row[0], "createdAt": row[1], "updatedAt": row[2], "turns": turns}

    def rename(self, user_id: str, session_id: str, title: str) -> bool:
        with self._lock:
            cur = self.conn.execute(
                "UPDATE chat_sessions SET title=? WHERE user_id=? AND session_id=?", (title, user_id, session_id)
            )
            self.conn.commit()
            return cur.rowcount == 1

    def delete(self, user_id: str, session_id: str) -> bool:
        with self._lock:
            cur = self.conn.execute("DELETE FROM chat_sessions WHERE user_id=? AND session_id=?", (user_id, session_id))
            self.conn.execute("DELETE FROM chat_logs WHERE user_id=? AND session_id=?", (user_id, session_id))
            self.conn.commit()
            return cur.rowcount == 1
