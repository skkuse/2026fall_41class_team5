"""Real-catalog course source for the solver (private_data/catalog.db, built by tools/ingest).

Absent DB -> `available()` is False and callers fall back to synthetic seed courses. Nothing here
writes to the DB or logs row content. Irregular blocks (see contracts/periods.json) are counted,
not loaded.
"""

import os
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.features.reviews import service as reviews

from . import slots
from .conditions import _TOPICS
from .models import Course
from .ranking import home_prefixes, is_general_education, is_graduate, static_rank, tier_of

REAL_SOURCE = "real:everytime_2026-2"
SYNTHETIC_SOURCE = "synthetic"
_DAYS = {0: "MON", 1: "TUE", 2: "WED", 3: "THU", 4: "FRI"}
_TYPE_CATEGORY = {
    # catalog type -> GLS 영역 used by graduation rules (전공핵심 = 전공코어 in GLS)
    "전공핵심": "전공코어",
    "전공코어": "전공코어",  # kingoinfo 강좌시간표 gives the GLS 영역 directly
    "전공일반": "전공심화",
    "전공심화": "전공심화",
    "전공": "전공심화",
    "실험실습": "실험실습",
    "교양": "교양",
}
_ROOT = Path(__file__).resolve().parents[4]
# 요람 p.243 학부대학 교육과정 영역 구성표: GED + area letter -> GLS 영역
_GE_AREA = {
    "C": "성균인성·리더십", "M": "고전·명저", "T": "창의", "W": "소통과사고", "G": "글로벌",
    "H": "인간/문화", "S": "사회/역사", "N": "자연/과학/기술", "I": "인문사회과학기반", "B": "자연과학기반",
}  # fmt: skip


def _ge_area(code: str) -> str:
    if code.startswith("DAS"):
        return "DS기반" if code.startswith("DASF") else "DS심화"
    return _GE_AREA.get(code[3:4], "교양") if code.startswith("GED") else "교양"


@dataclass(frozen=True)
class Pool:
    courses: tuple[Course, ...]
    irregular: int  # sections excluded: no class time listed, or a weekend block
    total: int  # candidate sections considered (scheduled + excluded)


def catalog_path() -> Path | None:
    path = Path(os.getenv("CP_CATALOG_DB") or _ROOT / "private_data" / "catalog.db")
    return path if path.is_file() else None


def available() -> bool:
    return catalog_path() is not None


@lru_cache(maxsize=4)
def _db_source(path: str, mtime: float) -> str | None:  # noqa: ARG001 (cache key)
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as con:
        row = con.execute("SELECT source FROM sections LIMIT 1").fetchone()
    return row[0] if row and row[0] else None


def real_source() -> str:
    """'real:<sections.source>' (e.g. real:kingoinfo_2026-2), so notes name the catalog actually loaded."""
    path = catalog_path()
    found = _db_source(str(path), path.stat().st_mtime) if path else None
    return f"real:{found}" if found else REAL_SOURCE


def source_label() -> str:
    return real_source() if available() else SYNTHETIC_SOURCE


def _hm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def _topics(name: str) -> tuple[str, ...]:
    low = name.lower()
    return tuple(key for key, words in _TOPICS.items() if any(w.lower() in low for w in words))


def _category(row: sqlite3.Row, in_dept: bool) -> str | None:
    """None = not a candidate. `type` exists only if the ingest kept it; otherwise infer."""
    kind = row["type"] if "type" in row.keys() else None  # noqa: SIM118 (sqlite3.Row)
    if kind is not None:
        first = kind.split("/")[0]
        if first.startswith("전공(대학원)") or first in ("교직", "기타"):
            return None
        if first == "DS":
            return _ge_area(row["course_code"])
        category = _TYPE_CATEGORY.get(first)
        if category == "교양":
            return _ge_area(row["course_code"])
        return category if in_dept else None
    if is_general_education(row["course_code"]) or row["course_code"].startswith("DAS"):
        return _ge_area(row["course_code"])
    return "전공심화" if in_dept else None


@lru_cache(maxsize=8)
def _load(path: str, mtime: float, department: str, stats_key: tuple) -> Pool:  # noqa: ARG001 (cache key)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        dept_ids = {
            r[0]
            for r in con.execute(
                "SELECT cs.subject_id FROM category_subjects cs JOIN categories c ON c.category_id=cs.category_id "
                "WHERE c.category_name = ?",
                (department,),
            )
        }
        prefixes = home_prefixes(
            r[0]
            for r in con.execute(
                "SELECT DISTINCT s.course_code FROM sections s JOIN category_subjects cs ON cs.subject_id=s.subject_id "
                "JOIN categories c ON c.category_id=cs.category_id WHERE c.category_name = ?",
                (department,),
            )
            if not is_graduate(r[0])
        )
        blocks: dict[str, list[sqlite3.Row]] = {}
        for r in con.execute("SELECT * FROM timeplaces ORDER BY subject_id, seq"):
            blocks.setdefault(r["subject_id"], []).append(r)
        courses: list[Course] = []
        irregular = total = 0
        for row in con.execute("SELECT * FROM sections ORDER BY course_code, section, subject_id"):
            category = _category(row, row["subject_id"] in dept_ids)
            if category is None or is_graduate(row["course_code"]) or not (row["credit"] or 0) > 0:
                continue
            total += 1
            schedule, times, ok = [], [], bool(blocks.get(row["subject_id"]))
            place = next((b["place"] for b in blocks.get(row["subject_id"], []) if b["place"]), None)
            for b in blocks.get(row["subject_id"], []):
                if b["day"] not in _DAYS:  # weekend: the API day type is MON-FRI only
                    ok = False
                    break
                lo, hi = _hm(b["start_time"]), _hm(b["end_time"])
                times.append((_DAYS[b["day"]], lo, hi))
                schedule.append((_DAYS[b["day"]], *slots.covering(lo, hi)))
            if not ok:
                irregular += 1
                continue
            tier = tier_of(row["course_code"], prefixes)
            lecture_id = row["lecture_id"] if "lecture_id" in row.keys() else None  # noqa: SIM118
            lecture_id = lecture_id or reviews.lecture_for_section(row["course_code"], row["section"])
            courses.append(
                Course(
                    row["subject_id"],
                    row["course_code"],
                    row["name"],
                    float(row["credit"]),
                    category,
                    tuple(dict.fromkeys(schedule)),
                    _topics(row["name"]),
                    (),
                    row["section"] or "",
                    place,
                    row["professor"],
                    lecture_id,
                    tier,
                    static_rank(row["name"], tier, lecture_id),
                    tuple(times),
                )  # fmt: skip
            )
        return Pool(tuple(courses), irregular, total)
    finally:
        con.close()


def load_pool(department: str) -> Pool | None:
    path = catalog_path()
    if path is None:
        return None
    stats = reviews.private_dir() / "review_stats.json"
    stats_key = (str(stats), stats.stat().st_mtime) if stats.is_file() else ()
    return _load(str(path), path.stat().st_mtime, department, stats_key)


def known_codes() -> set[str] | None:
    path = catalog_path()
    if path is None:
        return None
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as con:
        return {r[0] for r in con.execute("SELECT course_code FROM courses")}
