from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

import yaml

from app.features.timetable.seed import SEED_COURSES

_ROOT = Path(__file__).resolve().parents[4]
_CODE = re.compile(r"\b[A-Za-z]{2,}\d{3,}\b")
_TIME = re.compile(r"(월|화|수|목|금)(?:요일)?\s*(\d{1,2})(?::(\d{2}))?\s*(?:시)?")
_TOPICS_PATH = Path(__file__).resolve().parents[3] / "config" / "topics.yaml"
_PERIODS_PATH = _ROOT / "contracts" / "periods.json"
_DAY_ONLY = re.compile(r"(월|화|수|목|금)요일")
_DAY_KEYS = {"월": "MON", "화": "TUE", "수": "WED", "목": "THU", "금": "FRI", "토": "SAT", "일": "SUN"}
# Words that ask about courses in general; they never narrow the catalog by course name.
_COURSE_WORDS = frozenset(
    "강의 수업 과목 교과목 시간표 추천 교수 교수님 언제 언제야 어때 어려워 쉬운 후기 난이도 있어 뭐 찾아줘 주제 수강".split()
)


def _day_key(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return _DAY_KEYS.get(text[0], text[:3].upper())


def _row_days(row: dict[str, object]) -> set[str]:
    days = {_day_key(day) for day, _, _ in row.get("times") or ()}
    days.add(_day_key(row.get("day")))
    return {d for d in days if d}


def _periods() -> dict[int, tuple[str, str]]:
    try:
        import json

        data = json.loads(_PERIODS_PATH.read_text(encoding="utf-8"))
        return {int(p["period"]): (str(p["start"]), str(p["end"])) for p in data.get("periods", [])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _name_tokens(question: str) -> list[str]:
    from ..core.evidence import normalize_query

    raw = [t for t in re.split(r"[\s,.!?]+", question) if t]
    terms = [*normalize_query(question).terms, *raw]
    out = []
    for term in terms:
        token = CatalogTool._normalize(term)
        if len(token) >= 2 and token not in _COURSE_WORDS and not _CODE.fullmatch(token) and token not in out:
            out.append(token)
    return out


def _topics() -> dict[str, tuple[str, ...]]:
    if _TOPICS_PATH.is_file():
        raw = yaml.safe_load(_TOPICS_PATH.read_text(encoding="utf-8")) or {}
        return {key: tuple(str(word).lower() for word in words) for key, words in raw.items()}
    return {"ai": ("ai", "인공지능"), "data": ("data", "데이터"), "software": ("software", "소프트웨어")}


_NAMES_CACHE: dict[str, object] = {"key": None, "names": ()}


def course_names() -> tuple[str, ...]:
    """Normalized course names (3+ characters) of the active catalog, read once per catalog file change."""
    path = catalog_path()
    key = (str(path), path.stat().st_mtime_ns) if path else "synthetic"
    if _NAMES_CACHE["key"] != key:
        tool = CatalogTool()
        try:
            rows = tool._real() if path else tool._synthetic()
        except (OSError, sqlite3.Error):
            rows = []
        names = {CatalogTool._normalize(str(row.get("name", ""))) for row in rows}
        _NAMES_CACHE["key"], _NAMES_CACHE["names"] = key, tuple(sorted(n for n in names if len(n) >= 3))
    return _NAMES_CACHE["names"]  # type: ignore[return-value]


def mentions_course(question: str) -> bool:
    """The question names a catalog course ("대학영어 시간", "인공지능개론 몇 학점?")."""
    compact = CatalogTool._normalize(question)
    return any(name in compact for name in course_names())


def mentions_course_prefix(question: str) -> bool:
    """A word of three or more letters starts a catalog course name ("자료구조 어려워?" → 자료구조개론)."""
    from ..core.evidence import _PARTICLES

    words = {CatalogTool._normalize(_PARTICLES.sub("", word)) for word in question.split()}
    return any(len(word) >= 3 and name.startswith(word) for word in words for name in course_names())


def catalog_path() -> Path | None:
    path = Path(os.getenv("CP_CATALOG_DB") or _ROOT / "private_data" / "catalog.db")
    return path if path.is_file() else None


def _tag_weights(user_id: str) -> dict[str, float]:
    """Learned `tag:<topic>` weights from the shared PreferenceStore (no identity, no raw events)."""
    try:
        from app.shared import preference_store

        return {k: round(v, 3) for k, v in preference_store.weights(user_id).items() if k.startswith("tag:")}
    except (ImportError, OSError, sqlite3.Error):
        return {}


def _preference_score(row: dict[str, object], weights: dict[str, float], topics: dict[str, tuple[str, ...]]) -> float:
    """Sum of positive learned weights whose topic words appear in the course name/categories."""
    hay = f"{row.get('name', '')} {' '.join(str(x) for x in row.get('categories', ()) or ())}".lower()
    score = 0.0
    for key, weight in weights.items():
        if weight <= 0 or not key.startswith("tag:"):
            continue
        if any(word in hay for part in key[4:].split("_") for word in topics.get(part, ())):
            score += weight
    return score


def load_user_context(user_id: str) -> dict[str, object]:
    """Read only profile fields and learned tag weights needed for ranking; never returns PII."""
    try:
        from app.features.memory import db
        from app.shared import profile_store

        profile = profile_store.get(user_id)
        if profile is None:
            return {"department": None, "interests": [], "completed": set(), "preferenceWeights": {}}
        try:  # the table is created lazily by the transcript step; freshmen never have it
            completed = {
                r[0] for r in db.conn().execute("SELECT course_code FROM completed_courses WHERE user_id=?", (user_id,))
            }
        except sqlite3.OperationalError:
            completed = set()
        return {
            "department": profile.department,
            "interests": list(profile.interests),
            "completed": completed,
            "preferenceWeights": _tag_weights(user_id),
        }
    except (ImportError, OSError):
        return {"department": None, "interests": [], "completed": set(), "preferenceWeights": {}}


class CatalogTool:
    source = "catalog:everytime_2026-2"

    def search(self, question: str, context: dict[str, object] | None = None) -> list[dict[str, object]]:
        context = context or {}
        code = (_CODE.search(question) or [None])[0]
        prof = None
        professor = re.search(r"([가-힣]{1,4}|[A-Za-z]{2,})(?:교수| 교수님| 선생님?)", question)
        if professor and professor.group(1) not in _COURSE_WORDS:
            prof = professor.group(1)
        day_time = _TIME.search(question)
        day_only = None if day_time else _DAY_ONLY.search(question)
        topics = _topics()
        topic = next((key for key, words in topics.items() if any(w in question.lower() for w in words)), None)
        rows = self._real() if catalog_path() else self._synthetic()
        out = []
        for row in rows:
            hay = f"{row['name']} {row['code']} {row.get('professor') or ''}".lower()
            department = context.get("department")
            if department and row.get("departments") and department not in row["departments"]:
                continue
            if code and code.lower() not in hay:
                continue
            if prof and prof.lower() not in hay:
                continue
            if day_time and (
                _day_key(row.get("day")) != _DAY_KEYS[day_time.group(1)]
                or not self._hour_matches(row.get("start_time"), int(day_time.group(2)))
            ):
                continue
            if day_only and _DAY_KEYS[day_only.group(1)] not in _row_days(row):
                continue
            category_hay = " ".join(str(x) for x in row.get("categories", ())).lower()
            if topic and not any(w in f"{hay} {category_hay}" for w in topics[topic]):
                continue
            if row["code"] in context.get("completed", set()):
                continue
            out.append(row)
        # A word of the question that is part of a course name ("자료구조" in 자료구조개론) narrows to those courses.
        tokens = _name_tokens(question)
        by_name = [row for row in out if any(t in self._normalize(str(row["name"])) for t in tokens)]
        if by_name:
            out = by_name
        normalized_question = self._normalize(question)
        weights = context.get("preferenceWeights") or {}
        interests = context.get("interests", [])
        for row in out:
            normalized_name = self._normalize(str(row["name"]))
            exact = normalized_name in normalized_question
            # Explicit matches first, then learned preferences and profile interests; code only breaks ties.
            row["_relevance"] = (
                0 if exact else 1,
                -sum(w in normalized_name for w in (topics.get(topic, ()) if topic else ())),
                -_preference_score(row, weights, topics),
                0 if any(str(i).lower() in str(row["name"]).lower() for i in interests) else 1,
                str(row["code"]),
            )
        out.sort(key=lambda r: r["_relevance"])
        for row in out:
            row.pop("_relevance", None)
        return out[:5]

    def _real(self):
        path = catalog_path()
        assert path
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute("SELECT * FROM sections ORDER BY course_code, section").fetchall()
            departments = {}
            for item in con.execute(
                "SELECT cs.subject_id, c.category_name FROM category_subjects cs JOIN categories c ON c.category_id=cs.category_id"
            ):
                departments.setdefault(item["subject_id"], set()).add(item["category_name"])
            places = {}
            for p in con.execute("SELECT * FROM timeplaces ORDER BY subject_id, seq"):
                places.setdefault(p["subject_id"], []).append(p)
            return [
                {
                    "code": r["course_code"],
                    "name": r["name"],
                    "professor": r["professor"],
                    "section": r["section"],
                    "lecture_id": r["lecture_id"],
                    "credit": r["credit"],
                    "day": places[r["subject_id"]][0]["day_name"] if r["subject_id"] in places else None,
                    "start_time": places[r["subject_id"]][0]["start_time"] if r["subject_id"] in places else None,
                    "times": [(p["day_name"], p["start_time"], p["end_time"]) for p in places.get(r["subject_id"], [])],
                    "categories": sorted(departments.get(r["subject_id"], set())),
                    "departments": departments.get(r["subject_id"], set()),
                }
                for r in rows
            ]

    def _synthetic(self):
        periods = _periods()
        rows = []
        for c in SEED_COURSES:
            times = [
                (day, periods[first][0], periods[last][1])
                for day, first, last in c.schedule
                if first in periods and last in periods
            ]
            rows.append(
                {
                    "code": c.code,
                    "name": c.name,
                    "professor": c.professor,
                    "section": c.section,
                    "lecture_id": c.course_id,
                    "credit": c.credits,
                    "day": (c.schedule[0][0] if c.schedule else None),
                    "start_time": times[0][1] if times else None,
                    "times": times,
                }
            )
        return rows

    @staticmethod
    def _hour_matches(value, hour):
        return bool(value) and int(str(value).split(":")[0]) == hour

    @staticmethod
    def _normalize(value: str) -> str:
        return re.sub(r"[\s\-_·.,!?()]+", "", value).lower()
