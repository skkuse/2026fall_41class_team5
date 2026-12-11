"""Commute basis for a plan (rules, CON-005). The profile stores one number, "통학 시간 (분, 0~180)": the unit is
minutes, but the screen does not say one-way or round trip, so it is never doubled. A missing value stays missing.
Home <-> school time is never used as the 인사캠 <-> 자과캠 travel time (that needs a separate standard)."""

from __future__ import annotations

from app.features.memory import db

from .models import Course

_ORDER = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
_KO = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금", "SAT": "토", "SUN": "일"}


def commute_minutes(user_id: str) -> tuple[str | None, int | None]:
    """(residence, minutes) from the profile; minutes only for commuters and only when entered."""
    row = db.conn().execute("SELECT residence, commute_minutes FROM users WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        return None, None
    return row["residence"], (row["commute_minutes"] if row["residence"] == "commute" else None)


def _day(code: str) -> str:
    return str(code).upper()[:3]


def attendance_days(courses: list[Course]) -> list[str]:
    """Days with at least one in-person class. A course without times adds nothing (unknown, not a day)."""
    days = {_day(d) for c in courses for d, _s, _e in c.schedule}
    return sorted(days, key=lambda d: _ORDER.index(d) if d in _ORDER else 9)


def day_names(days: list[str]) -> str:
    return "·".join(_KO.get(d, d) for d in days)


def basis(user_id: str, days: list[str]) -> str | None:
    """One line for commuters; None for dorm residents. Never claims a round trip."""
    residence, minutes = commute_minutes(user_id)
    if residence != "commute":
        return None
    n = len(days)
    if minutes is None:
        return f"통학 시간이 입력되지 않아 등교 {n}일({day_names(days)})만 보여 드려요."
    return (
        f"통학: 주간 등교 {n}일({day_names(days)}) · 입력하신 통학 시간 {minutes}분(편도/왕복 미확인) × {n}일. "
        "캠퍼스별 통학 시간은 구분하지 않은 추정이에요."
    )


def summary(total: float, joined: str, days: list[str]) -> str:
    return f"{total:g}학점 · {joined} 포함 · {len(days)}일 등교"


CAMPUS_NOTE = (
    "캠퍼스 간 이동 가능 여부 확인 필요: 카탈로그에 캠퍼스 정보가 없어 판단하지 않았고, "
    "집↔학교 통학시간은 캠퍼스 간 이동시간으로 쓰지 않아요."
)
