"""SQLite (CP_DB) store for completed courses, keyed by user_id."""

from app.features.memory import db

_SCHEMA = """
CREATE TABLE IF NOT EXISTS completed_courses (
  record_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, course_code TEXT NOT NULL,
  course_name TEXT NOT NULL, credits REAL NOT NULL, category TEXT NOT NULL, area TEXT NOT NULL,
  semester TEXT NOT NULL, source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS completed_courses_user ON completed_courses(user_id);
"""


def _conn():
    c = db.conn()
    with db.LOCK:
        c.executescript(_SCHEMA)
    return c


def list_rows(user_id: str) -> list[dict]:
    with db.LOCK:
        rows = (
            _conn().execute("SELECT * FROM completed_courses WHERE user_id=? ORDER BY record_id", (user_id,)).fetchall()
        )
    return [
        {"recordId": r["record_id"], "courseCode": r["course_code"], "courseName": r["course_name"],
         "credits": r["credits"], "category": r["category"], "area": r["area"], "semester": r["semester"],
         "source": r["source"]}
        for r in rows
    ]  # fmt: skip


def replace_rows(user_id: str, courses: list[dict]) -> None:
    with db.LOCK:
        c = _conn()
        c.execute("DELETE FROM completed_courses WHERE user_id=?", (user_id,))
        c.executemany(
            "INSERT INTO completed_courses(user_id, course_code, course_name, credits, category, area, semester, source) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    user_id,
                    x["courseCode"],
                    x["courseName"],
                    x["credits"],
                    x["category"],
                    x["area"],
                    x["semester"],
                    x["source"],
                )
                for x in courses
            ],
        )
        c.commit()
