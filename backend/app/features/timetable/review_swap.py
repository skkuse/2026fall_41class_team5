"""Review evidence per section and single-course swaps in a generated plan (beta, rules only, CON-005).

Evidence scope for one catalog section (review statistics only; review text never reaches the app):
- `same_professor`: the section's own lecture id has statistics and the reviewed professor is this section's
  professor -> its past semesters count toward this section (semester range shown).
- `other_professor`: no own statistics, but another current section of the same course code taught by a different
  professor has some -> shown as course reference only, never as this section's evidence.
- `none`: nothing linked. "후기 미확보" is not a low score and not a heavy workload.
A name-only match is never used (the catalog lecture id or the course code must match).

Swap: replace one course of a stored plan with another section of the same course. Every other course stays.
The new plan must pass the verifier (no overlap, credits); it is stored as a new generated plan so the normal save
(and its re-check against the catalog) applies.
"""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache

from app.contracts import timetable as T
from app.contracts.common import Slot
from app.errors import ApiError
from app.features.reviews import service as reviews

from . import store
from .models import Course
from .verifier import verify_plan

LOW_SAMPLE = 5
RECENT_FROM = "2025-1"  # latest review older than this -> the UI says recent evidence is thin
_WORKLOAD = (
    ("assignment", "과제"),
    ("team_project", "팀플"),
    ("exam", "시험"),
    ("quiz", "퀴즈"),
    ("presentation", "발표"),
    ("practice_lab", "실습"),
    ("attendance", "출석"),
)
_DAYS = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금", "SAT": "토", "SUN": "일"}


def _norm(name: str | None) -> str:
    return re.sub(r"\s", "", name or "")


def _own_stats(course: Course) -> dict | None:
    row = reviews.stats_for(course.lecture_id) if course.lecture_id else None
    if row is None or not course.professor or _norm(row.get("professor")) != _norm(course.professor):
        return None  # a professor mismatch is uncertain: not this section's evidence
    return row


def _brief(row: dict) -> dict:
    n = int(row.get("review_count") or 0)
    shares = row.get("keyword_mention_share") or {}
    counts = row.get("keyword_mentions") or {}
    hist = {str(k): int(v or 0) for k, v in (row.get("rating_histogram") or {}).items()}
    low, high = hist.get("1", 0) + hist.get("2", 0), hist.get("4", 0) + hist.get("5", 0)
    return {
        "reviewCount": n,
        "lowSample": n < LOW_SAMPLE,
        "semesters": f"{row.get('first_semester')}~{row.get('latest_semester')}" if row.get("first_semester") else None,
        "meanRating": row.get("mean_rating"),
        "mentions": [
            {
                "key": key,
                "label": label,
                "share": round(float(shares.get(key) or 0), 3),
                "count": min(int(counts.get(key) or 0), n) if counts else None,  # absent key = not mentioned
            }
            for key, label in _WORKLOAD
        ],
        "split": bool(n and low / n >= 0.25 and high / n >= 0.25),
        "recent": (str(row.get("latest_semester") or "") >= RECENT_FROM) if row.get("latest_semester") else None,
    }


def _summary(course: Course) -> dict | None:
    found = reviews.summarize(course.lecture_id) if course.lecture_id else None
    return found.model_dump() if found is not None else None


def evidence(course: Course, pool: list[Course]) -> dict:
    own = _own_stats(course)
    others = []
    for other in pool:
        if other.code != course.code or _norm(other.professor) == _norm(course.professor):
            continue
        row = _own_stats(other)
        if row and all(o["professor"] != other.professor for o in others):
            others.append({"professor": other.professor, "reviewCount": int(row.get("review_count") or 0)})
    if own:
        scope, detail = "same_professor", _brief(own)
    elif others:
        scope, detail = "other_professor", None
    else:
        scope, detail = "none", None
    return {
        "courseId": course.course_id,
        "courseCode": course.code,
        "section": course.section,
        "courseName": course.name,
        "professor": course.professor,
        "scope": scope,
        "own": detail,
        "summary": _summary(course) if own else None,
        "otherProfessors": others,
    }


def catalog_sections() -> list[Course]:
    """Every section of the catalog (all departments) with just what evidence needs; read-only, cached per file."""
    from . import catalog_source

    path = catalog_source.catalog_path()
    return list(_sections(str(path), path.stat().st_mtime)) if path else []


@lru_cache(maxsize=2)
def _sections(path: str, mtime: float) -> tuple[Course, ...]:  # noqa: ARG001 (cache key)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT subject_id, course_code, section, name, professor, credit, lecture_id FROM sections")
        return tuple(
            Course(
                course_id=str(r[0]),
                code=r[1],
                name=r[3],
                credits=float(r[5] or 0),
                category="",
                schedule=(),
                section=str(r[2] or ""),
                professor=r[4],
                lecture_id=str(r[6]) if r[6] else None,
            )  # fmt: skip
            for r in rows
        )
    finally:
        con.close()


def _times(course: Course) -> str:
    blocks = course.times or tuple((d, s, e) for d, s, e in course.schedule)
    if course.times:
        return ", ".join(
            f"{_DAYS.get(d, d)} {s // 60:02d}:{s % 60:02d}-{e // 60:02d}:{e % 60:02d}" for d, s, e in blocks
        )
    return ", ".join(f"{_DAYS.get(d, d)} {s}-{e}교시" for d, s, e in blocks)


def _load(user_id: str, timetable_id: int) -> tuple[T.TimetablePlan, str]:
    found = store.get_plan(user_id, timetable_id)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "시간표를 찾을 수 없어요.")
    return T.TimetablePlan.model_validate_json(found[0]), found[1]


def _as_course(c: T.TimetableCourse, pool_by_id: dict[str, Course]) -> Course:
    known = pool_by_id.get(c.courseId)
    if known is not None:
        return known
    return Course(
        course_id=c.courseId, code=c.courseCode, name=c.courseName, credits=c.credits, category=c.category,
        schedule=tuple((s.day, s.startPeriod, s.endPeriod) for s in c.schedule), section=c.section,
    )  # fmt: skip


def alternatives(user_id: str, timetable_id: int, course_id: str, pool: list[Course]) -> dict:
    plan, _ = _load(user_id, timetable_id)
    by_id = {c.course_id: c for c in pool}
    current = next((c for c in plan.courses if c.courseId == course_id), None)
    if current is None:
        raise ApiError(404, "NOT_FOUND", "이 시간표에 없는 과목이에요.")
    rest = [_as_course(c, by_id) for c in plan.courses if c.courseId != course_id]
    picked = _as_course(current, by_id)
    options = []
    for cand in pool:
        if cand.code != picked.code or cand.course_id == picked.course_id:
            continue
        check = verify_plan([*rest, cand], 0, 99)
        ev = evidence(cand, pool)
        options.append(
            {
                **ev,
                "times": _times(cand),
                "fits": check.valid,
                "why": None if check.valid else "다른 과목과 시간이 겹쳐요",
            }
        )
    options.sort(
        key=lambda o: (not o["fits"], o["scope"] != "same_professor", -((o["own"] or {}).get("reviewCount") or 0))
    )
    return {"current": {**evidence(picked, pool), "times": _times(picked)}, "alternatives": options}


def swap(user_id: str, timetable_id: int, course_id: str, replacement_id: str, pool: list[Course]) -> dict:
    plan, semester = _load(user_id, timetable_id)
    by_id = {c.course_id: c for c in pool}
    current = next((c for c in plan.courses if c.courseId == course_id), None)
    new = by_id.get(replacement_id)
    if current is None or new is None:
        raise ApiError(404, "NOT_FOUND", "교체할 과목을 찾을 수 없어요.")
    if new.code != current.courseCode:
        raise ApiError(422, "VALIDATION_ERROR", "같은 과목의 다른 분반으로만 바꿀 수 있어요.")
    rest = [_as_course(c, by_id) for c in plan.courses if c.courseId != course_id]
    check = verify_plan([*rest, new], 0, 99)
    if not check.valid:
        raise ApiError(409, "SWAP_CONFLICT", "다른 과목과 시간이 겹쳐서 바꿀 수 없어요.")
    summary = reviews.summarize(new.lecture_id) if _own_stats(new) else None
    replaced = T.TimetableCourse(
        courseId=new.course_id, courseCode=new.code, section=new.section, courseName=new.name,
        credits=new.credits, category=current.category,
        schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in new.schedule],
        classroom=new.classroom, reviewSummary=summary,
        reason=f"교체한 분반 · {new.professor or '교수 미상'}",
    )  # fmt: skip
    courses = [replaced if c.courseId == course_id else c for c in plan.courses]
    total = sum(c.credits for c in courses)
    new_id = store.add_plan(user_id, semester)
    out = plan.model_copy(
        update={
            "timetableId": new_id,
            "courses": courses,
            "totalCredits": total,
            "reason": f"{total:g}학점 · {current.courseName} 분반 교체",
        }
    )
    store.put_plan(user_id, new_id, out.model_dump_json())
    before = by_id.get(course_id) or _as_course(current, by_id)
    return {
        "plan": out.model_dump(),
        "change": {
            "from": {**evidence(before, pool), "times": _times(before)},
            "to": {**evidence(new, pool), "times": _times(new)},
        },
    }
