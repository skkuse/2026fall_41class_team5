"""SQLite persistence (CP_DB) for generated and saved timetables, keyed by user_id.

Every query filters on user_id, so one user's ids are never visible to another (IDOR).
"""

import json

from app.features.memory import db

_SCHEMA = """
CREATE TABLE IF NOT EXISTS timetable_plans (
  timetable_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, plan_json TEXT NOT NULL,
  semester TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS timetable_plans_user ON timetable_plans(user_id);
CREATE TABLE IF NOT EXISTS saved_timetables (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, timetable_id INTEGER NOT NULL,
  semester TEXT NOT NULL, total_credits REAL NOT NULL, course_codes TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS saved_timetables_user ON saved_timetables(user_id);
CREATE TABLE IF NOT EXISTS academic_status (
  user_id TEXT PRIMARY KEY, second_major TEXT, transfer INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);
"""


def _conn():
    c = db.conn()
    with db.LOCK:
        c.executescript(_SCHEMA)  # IF NOT EXISTS: cheap, and safe after db.reset()
    return c


def replace_plans(user_id: str, semester: str, plans: list, now: str) -> list[int]:
    """Drop the user's previous generated plans, store `plans` (pydantic models) and return the new ids."""
    with db.LOCK:
        c = _conn()
        try:
            c.execute("DELETE FROM timetable_plans WHERE user_id=?", (user_id,))
            ids = []
            for _ in plans:
                cur = c.execute(
                    "INSERT INTO timetable_plans(user_id, plan_json, semester, created_at) VALUES (?,?,?,?)",
                    (user_id, "{}", semester, now),
                )
                ids.append(cur.lastrowid)
            c.commit()
            return ids
        except Exception:
            c.rollback()
            raise


def add_plan(user_id: str, semester: str) -> int:
    """One more generated plan for the user (a swap result) without dropping the others; fill it with put_plan."""
    from app.fakes import state

    with db.LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO timetable_plans(user_id, plan_json, semester, created_at) VALUES (?,?,?,?)",
            (user_id, "{}", semester, state.now_iso()),
        )
        c.commit()
        return int(cur.lastrowid)


def put_plan(user_id: str, timetable_id: int, plan_json: str) -> None:
    with db.LOCK:
        _conn().execute(
            "UPDATE timetable_plans SET plan_json=? WHERE timetable_id=? AND user_id=?",
            (plan_json, timetable_id, user_id),
        )
        _conn().commit()


def get_plan(user_id: str, timetable_id: int) -> tuple[str, str] | None:
    with db.LOCK:
        row = _conn().execute(
            "SELECT plan_json, semester FROM timetable_plans WHERE timetable_id=? AND user_id=?", (timetable_id, user_id)
        ).fetchone()  # fmt: skip
    return (row["plan_json"], row["semester"]) if row else None


def saved_rows(user_id: str) -> list[dict]:
    with db.LOCK:
        rows = _conn().execute("SELECT * FROM saved_timetables WHERE user_id=? ORDER BY seq", (user_id,)).fetchall()
    return [
        {"timetableId": r["timetable_id"], "semester": r["semester"], "totalCredits": r["total_credits"],
         "courseCodes": json.loads(r["course_codes"]), "createdAt": r["created_at"]}
        for r in rows
    ]  # fmt: skip


def has_saved(user_id: str) -> bool:
    with db.LOCK:
        return (
            _conn().execute("SELECT 1 FROM saved_timetables WHERE user_id=? LIMIT 1", (user_id,)).fetchone() is not None
        )


def save(user_id: str, row: dict, overwrite: bool) -> None:
    with db.LOCK:
        c = _conn()
        try:
            if overwrite:
                c.execute("DELETE FROM saved_timetables WHERE user_id=?", (user_id,))
            c.execute(
                "INSERT INTO saved_timetables(user_id, timetable_id, semester, total_credits, course_codes, created_at) VALUES (?,?,?,?,?,?)",
                (
                    user_id,
                    row["timetableId"],
                    row["semester"],
                    row["totalCredits"],
                    json.dumps(row["courseCodes"]),
                    row["createdAt"],
                ),
            )
            c.commit()
        except Exception:
            c.rollback()
            raise


def get_status(user_id: str) -> dict:
    """복수전공 학과 / 편입 여부 the student told the timetable (graduation rules only; not part of the P4 profile)."""
    with db.LOCK:
        row = _conn().execute("SELECT * FROM academic_status WHERE user_id=?", (user_id,)).fetchone()
    return (
        {"secondMajor": row["second_major"], "transfer": bool(row["transfer"])}
        if row
        else {"secondMajor": None, "transfer": False}
    )


def put_status(user_id: str, second_major: str | None, transfer: bool, now: str) -> None:
    with db.LOCK:
        c = _conn()
        c.execute(
            "INSERT INTO academic_status(user_id, second_major, transfer, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET second_major=excluded.second_major, transfer=excluded.transfer, "
            "updated_at=excluded.updated_at",
            (user_id, second_major, int(transfer), now),
        )
        c.commit()
