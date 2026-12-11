"""Canonical real-mode academic-profile reads over the shared CP_DB users row."""

import json
from dataclasses import dataclass

from app.features.memory import db


@dataclass(frozen=True)
class AcademicProfile:
    user_id: str
    department: str | None
    admission_year: int | None
    interests: tuple[str, ...]
    hobbies: tuple[str, ...]
    goals: tuple[str, ...]
    residence: str | None
    onboarding_done: bool


def _list(value: str | None) -> tuple[str, ...]:
    try:
        values = json.loads(value or "[]")
    except (TypeError, ValueError):
        values = []
    return tuple(item for item in values if isinstance(item, str))


class ProfileStore:
    def get(self, user_id: str) -> AcademicProfile | None:
        row = db.conn().execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            return None
        return AcademicProfile(
            user_id,
            row["department"],
            row["admission_year"],
            _list(row["interests"]),
            _list(row["hobbies"]),
            _list(row["goals"]),
            row["residence"],
            bool(row["onboarding_done"]),
        )

    def campus(self, user_id: str) -> str | None:
        profile = self.get(user_id)
        if not profile or not profile.department:
            return None
        try:  # P4's official department catalog (data/academic/departments.json)
            from app.features.profile.departments import department_campus
        except ImportError:  # until P4's catalog module lands on develop
            from app.features.profile.service import _DEPT_CAMPUS

            return _DEPT_CAMPUS.get(profile.department)
        return department_campus(profile.department)

    def set_residence_if_missing(self, user_id: str, residence: str) -> None:
        """Persist a timetable-provided residence without overwriting onboarding data."""
        with db.LOCK:
            conn = db.conn()
            conn.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))
            conn.execute("UPDATE users SET residence=? WHERE user_id=? AND residence IS NULL", (residence, user_id))
            conn.commit()


profile_store = ProfileStore()
