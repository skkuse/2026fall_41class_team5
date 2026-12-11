"""Another department's courses (타과 수업) for Ask Campus: find, review evidence, add to a plan, swap (beta).

Rules only (CON-005). Facts come from the active catalog (`catalog_source`) and review statistics (counts only;
review text never reaches the app):
- A department named in the question ("경영학과 수업") wins over the profile's department.
- 0 sections of that department in the active catalog -> say so with the checked scope; never fall back to other
  departments or synthetic courses.
- The catalog has no cross-major enrolment restriction field, so every section is "수강 제한 미확인" (shown apart
  from anything verified). Graduation credit for a cross-major course is shown only when a rule says so (none yet).
- Review evidence per section: same course + same professor (semesters shown) is evidence; another professor's
  reviews are a course reference only and never rank or describe this section; no reviews is never a low score.
- Ordering never uses reviews: course level vs the stated year, then course code. Reviews decide only an explicit
  review request ("팀플 적은 ... 으로 바꿔줘"), and only between sections whose evidence can be compared.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

from app.contracts import timetable as T
from app.contracts.common import Slot

from . import catalog_source, review_swap, store
from .models import Course
from .ranking import is_general_education
from .verifier import verify_plan

COMPARE_MIN = 5  # a team-project comparison needs at least this many same-professor reviews per side
RECENT_FROM = review_swap.RECENT_FROM
RESTRICTION_UNKNOWN = "타과 수강 제한 미확인"
RESTRICTION_NOTE = (
    "연결된 카탈로그에는 타과생 수강 제한 정보가 없어요. 아래 분반은 모두 '수강 제한 미확인'이라 "
    "수강신청 전에 학과 공지나 수강편람에서 확인이 필요해요."
)
GRADUATION_NOTE = "타과 과목이 졸업요건(일반선택 등)으로 인정되는지는 확인된 규칙이 없어 표시하지 않아요."
_KEYS = (
    ("team_project", "팀 프로젝트"),
    ("assignment", "과제"),
    ("exam", "시험"),
    ("attendance", "출석"),
    ("presentation", "발표"),
    ("quiz", "퀴즈"),
    ("practice_lab", "실습"),
)
_DAYS = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금"}
_SUFFIX = re.compile(r"(학과|학부|전공)$")


# ---- catalog ---------------------------------------------------------------------------------------------------


def departments() -> tuple[str, ...]:
    """Department (category) names of the active catalog; graduate schools left out."""
    path = catalog_source.catalog_path()
    return _departments(str(path), path.stat().st_mtime) if path else ()


@lru_cache(maxsize=2)
def _departments(path: str, mtime: float) -> tuple[str, ...]:  # noqa: ARG001 (cache key)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT DISTINCT category_name FROM categories")]
    finally:
        con.close()
    return tuple(sorted(n for n in names if n and "대학원" not in n))


def find_department(text: str, own: str | None = None, names: tuple[str, ...] | None = None) -> str | None:
    """The department a question names: a full name ("경영학과") or its stem + 학 ("경영학 수업").
    The longest hit wins (글로벌경영학과 over 경영학과); the student's own department is not "another" one."""
    names = departments() if names is None else names
    compact = re.sub(r"\s", "", text or "")
    hits: list[tuple[int, str]] = []
    for name in names:
        if name in compact:
            hits.append((len(name), name))
            continue
        stem = _SUFFIX.sub("", name)
        if len(stem) >= 2 and stem != name and f"{stem}학" in compact:
            hits.append((len(stem), name))
    hits.sort(reverse=True)
    for _, name in hits:
        if name != own:
            return name
    return None


_DEPT_WORD = re.compile(r"([가-힣]{2,})(학과|학부)")
_NOT_A_DEPARTMENT = frozenset("해당 다른 본인 소속 각 어느 모든 같은 우리 내 이 그 타 본".split())
_ALIASES = {  # short forms students use -> catalog department name (kept only when the catalog has the target)
    "불문과": "프랑스어문학과", "불어불문학과": "프랑스어문학과", "독문과": "독어독문학과", "영문과": "영어영문학과",
    "국문과": "국어국문학과", "중문과": "중어중문학과", "노문과": "러시아어문학과", "한문과": "한문학과",
    "컴공과": "컴퓨터공학과", "경영과": "경영학과", "경제과": "경제학과", "심리과": "심리학과",
}  # fmt: skip
FUZZY_MIN = 0.8


@dataclass
class Resolution:
    found: list[str] = field(default_factory=list)  # catalog department names, in the order mentioned
    unknown: list[str] = field(default_factory=list)  # "…학과" words that match no department
    ambiguous: list[tuple[str, list[str]]] = field(default_factory=list)  # (word, equally likely names)
    notes: list[str] = field(default_factory=list)  # "프랑스문학과 → 프랑스어문학과로 이해했어요"
    suggestions: dict[str, list[str]] = field(default_factory=dict)  # unknown word -> closest names

    @property
    def any(self) -> bool:
        return bool(self.found or self.unknown or self.ambiguous)


def _stem(name: str) -> str:
    return _SUFFIX.sub("", name)


def _closest(word: str, names: tuple[str, ...]) -> list[tuple[float, str]]:
    stem = _stem(word)
    scored = [(SequenceMatcher(None, stem, _stem(n)).ratio(), n) for n in names if n.endswith(("학과", "학부"))]
    return sorted(scored, reverse=True)


def resolve_departments(text: str, own: str | None = None, names: tuple[str, ...] | None = None) -> Resolution:
    """Every department a message names, with the words that name none (never silently dropped or reused)."""
    names = departments() if names is None else names
    out = Resolution()
    compact = re.sub(r"\s", "", text or "")
    placed: list[tuple[int, str]] = []
    for name in names:
        stem = _stem(name)
        for needle in (name, f"{stem}학" if len(stem) >= 2 and stem != name else None):
            at = compact.find(needle) if needle else -1
            if at >= 0:
                placed.append((at, name))
                break
    # drop a name contained in a longer hit at the same place (경영학과 inside 글로벌경영학과)
    keep = [
        (at, n) for at, n in placed if not any(n != m and n in m and abs(at - (b + m.find(n))) <= 0 for b, m in placed)
    ]
    for _, name in sorted(keep):
        if name != own and name not in out.found:
            out.found.append(name)
    for short, target in _ALIASES.items():  # "불문과 수업": short forms have no 학과/학부 ending
        if (
            re.search(re.escape(short) + r"(?![목정제])", compact)
            and target in names
            and target != own
            and target not in out.found
        ):
            out.found.append(target)
            out.notes.append(f"{short} → {target}로 이해했어요.")
    for m in _DEPT_WORD.finditer(text or ""):
        word = m.group(1) + m.group(2)
        if m.group(1) in _NOT_A_DEPARTMENT or word in names or word == own:
            continue
        if any(word in n or n in word for n in out.found):
            continue  # already resolved by the exact/stem hit
        alias = _ALIASES.get(word)
        if alias in names:
            if alias != own and alias not in out.found:
                out.found.append(alias)
                out.notes.append(f"{word} → {alias}로 이해했어요.")
            continue
        close = [(r, n) for r, n in _closest(word, names) if r >= FUZZY_MIN]
        if len(close) == 1 or (close and close[0][0] - (close[1][0] if len(close) > 1 else 0) >= 0.05):
            if close[0][1] != own and close[0][1] not in out.found:
                out.found.append(close[0][1])
                out.notes.append(f"{word} → {close[0][1]}로 이해했어요.")
        elif close:
            out.ambiguous.append((word, [n for _, n in close[:3]]))
        else:
            out.unknown.append(word)
            out.suggestions[word] = [n for r, n in _closest(word, names)[:3] if r >= 0.4]
    return out


@lru_cache(maxsize=4)
def _dept_ids(path: str, mtime: float, department: str) -> frozenset[str]:  # noqa: ARG001 (cache key)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT cs.subject_id FROM category_subjects cs JOIN categories c ON c.category_id=cs.category_id "
            "WHERE c.category_name=?",
            (department,),
        )
        return frozenset(str(r[0]) for r in rows)
    finally:
        con.close()


SHARED_PREFIX_DEPARTMENTS = 40  # a course-code prefix listed under this many departments is college/university-wide


@lru_cache(maxsize=2)
def _shared_prefixes(path: str, mtime: float) -> frozenset[str]:  # noqa: ARG001 (cache key)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT substr(s.course_code,1,3), COUNT(DISTINCT cs.category_id) FROM sections s "
            "JOIN category_subjects cs ON cs.subject_id=s.subject_id GROUP BY 1"
        )
        return frozenset(p for p, n in rows if n >= SHARED_PREFIX_DEPARTMENTS)
    finally:
        con.close()


def sections(department: str) -> tuple[list[Course], int]:
    """(this department's own major sections with class times, sections it lists in the catalog in all).
    General-education sections the department also lists are left out (they are 교양, not 타과 전공)."""
    path = catalog_source.catalog_path()
    if path is None:
        return [], 0
    ids = _dept_ids(str(path), path.stat().st_mtime, department)
    shared = _shared_prefixes(str(path), path.stat().st_mtime)  # 문과대학전공탐색 etc.: listed by 80+ departments
    pool = catalog_source.load_pool(department)
    found = [
        c
        for c in (pool.courses if pool else ())
        if c.course_id in ids
        and not is_general_education(c.code)
        and not c.code.startswith("DAS")
        and c.code[:3] not in shared
    ]
    return found, len(ids)


def with_sections_of(pool: list[Course], course_ids: list[str]) -> list[Course]:
    """`pool` plus the sections of every department that lists one of `course_ids` (a 타과 course in a plan)."""
    known = {c.course_id for c in pool}
    missing = [i for i in course_ids if i not in known]
    path = catalog_source.catalog_path()
    if not missing or path is None:
        return pool
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        marks = ",".join("?" * len(missing))
        depts = {
            r[0]
            for r in con.execute(
                "SELECT DISTINCT c.category_name FROM category_subjects cs JOIN categories c "
                f"ON c.category_id=cs.category_id WHERE cs.subject_id IN ({marks})",
                missing,
            )
        }
    finally:
        con.close()
    out = list(pool)
    for dept in sorted(depts):
        for c in sections(dept)[0]:
            if c.course_id not in known:
                known.add(c.course_id)
                out.append(c)
    return out


def section_times(course_ids: list[str]) -> dict[str, str]:
    """Class times of catalog sections by id ("월 13:30-14:45, 수 12:00-13:15"), read-only; '시간 미정' is left out."""
    path = catalog_source.catalog_path()
    if path is None or not course_ids:
        return {}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        marks = ",".join("?" * len(course_ids))
        rows = con.execute(
            f"SELECT subject_id, day_name, start_time, end_time FROM timeplaces WHERE subject_id IN ({marks}) "
            "ORDER BY subject_id, seq",
            course_ids,
        )
        out: dict[str, list[str]] = {}
        for sid, day, start, end in rows:
            out.setdefault(str(sid), []).append(f"{day} {start}-{end}")
        return {k: ", ".join(v) for k, v in out.items()}
    finally:
        con.close()


def level(code: str) -> int | None:
    m = re.search(r"\d", code)
    return int(m.group(0)) if m else None


def ordered(courses: list[Course], year: int | None) -> list[Course]:
    """Course level closest to the stated year first (2학년 -> 2000번대), then code and section. No review score."""

    def key(c: Course) -> tuple:
        lv = level(c.code)
        return (abs(lv - year) if (year and lv) else 0, c.code, c.section)

    return sorted(courses, key=key)


def times(course: Course) -> str:
    if course.times:
        return ", ".join(
            f"{_DAYS.get(d, d)} {s // 60:02d}:{s % 60:02d}-{e // 60:02d}:{e % 60:02d}" for d, s, e in course.times
        )
    return ", ".join(f"{_DAYS.get(d, d)} {s}-{e}교시" for d, s, e in course.schedule) or "시간 미정"


# ---- review evidence -------------------------------------------------------------------------------------------


def review_detail(course: Course, pool: list[Course]) -> dict:
    """What the review statistics say about this section, with its scope. Counts, never shares alone."""
    ev = review_swap.evidence(course, pool)
    out: dict = {
        "scope": ev["scope"],
        "professor": course.professor,
        "otherProfessors": ev["otherProfessors"],
        "n": 0,
        "semesters": None,
        "mentions": [],
        "split": None,
        "recent": None,
        "low": False,
    }
    row = review_swap._own_stats(course) if ev["scope"] == "same_professor" else None
    if row is None:
        return out
    n = int(row.get("review_count") or 0)
    counts = row.get("keyword_mentions") or {}
    hist = {str(k): int(v or 0) for k, v in (row.get("rating_histogram") or {}).items()}
    low_r, high_r = hist.get("1", 0) + hist.get("2", 0), hist.get("4", 0) + hist.get("5", 0)
    latest = str(row.get("latest_semester") or "")
    out.update(
        n=n,
        semesters=f"{row.get('first_semester')}~{latest}" if row.get("first_semester") else None,
        mentions=[(label, min(int(counts.get(key) or 0), n)) for key, label in _KEYS],
        team=min(int(counts.get("team_project") or 0), n),
        split=(low_r, high_r) if n and low_r / n >= 0.25 and high_r / n >= 0.25 else None,
        recent=bool(latest) and latest >= RECENT_FROM,
        low=n < COMPARE_MIN,
    )
    return out


def review_text(d: dict) -> str:
    if d["scope"] == "same_professor":
        said = ", ".join(f"{label} {k}건" for label, k in d["mentions"] if k) or "과제·팀플·시험 등 언급 없음"
        parts = [f"동일 과목·교수 후기 {d['n']}건({d['semesters'] or '학기 미상'}) 중 {said}"]
        if d["low"]:
            parts.append(f"표본이 {COMPARE_MIN}건 미만이라 참고만 해 주세요")
        if d["split"]:
            parts.append(f"평가가 갈려요(별점 1~2점 {d['split'][0]}건, 4~5점 {d['split'][1]}건)")
        if d["recent"] is False:
            parts.append(f"최근 학기({RECENT_FROM} 이후) 후기는 없어요")
        return " · ".join(parts)
    if d["scope"] == "other_professor":
        names = ", ".join(f"{o['professor']} {o['reviewCount']}건" for o in d["otherProfessors"])
        return f"이 분반 교수 후기는 없어요. 다른 교수 후기(과목 참고, 이 분반 판단에는 쓰지 않음): {names}"
    return "후기 미확보 (낮은 평가라는 뜻이 아니에요)"


def team_share(d: dict) -> float | None:
    """Share of same-professor reviews that mention team projects, or None when it cannot be compared."""
    if d["scope"] != "same_professor" or d["n"] < COMPARE_MIN:
        return None
    return d["team"] / d["n"]


def team_text(d: dict) -> str:
    share = team_share(d)
    if share is None:
        return "팀플 비교 불가(동일 교수 후기 5건 미만 또는 없음)"
    return f"팀 프로젝트 언급 {d['n']}건 중 {d['team']}건({round(share * 100)}%)"


# ---- plans -----------------------------------------------------------------------------------------------------


def as_line(course: Course, department: str, label: str = "타과") -> T.TimetableCourse:
    return T.TimetableCourse(
        courseId=course.course_id, courseCode=course.code, section=course.section, courseName=course.name,
        credits=course.credits, category=f"{label} · {department}",
        schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in course.schedule],  # type: ignore[arg-type]
        classroom=course.classroom, reason=f"{department} 개설 · {RESTRICTION_UNKNOWN}",
    )  # fmt: skip


def add_course(
    user_id: str, plan: T.TimetablePlan, semester: str, course: Course, department: str, reason: str,
    label: str = "타과",
) -> T.TimetablePlan:  # fmt: skip
    """A new stored plan: `plan` + the 타과 course (the caller checked it fits). The original plan stays."""
    courses = [*plan.courses, as_line(course, department, label)]
    return _store(user_id, plan, semester, courses, reason)


def replace_course(
    user_id: str, plan: T.TimetablePlan, semester: str, old_id: str, new: Course, department: str, reason: str,
    label: str = "타과",
) -> T.TimetablePlan:  # fmt: skip
    courses = [as_line(new, department, label) if c.courseId == old_id else c for c in plan.courses]
    return _store(user_id, plan, semester, courses, reason)


def _store(user_id: str, plan: T.TimetablePlan, semester: str, courses: list, reason: str) -> T.TimetablePlan:
    total = sum(c.credits for c in courses)
    new_id = store.add_plan(user_id, semester)
    out = plan.model_copy(update={"timetableId": new_id, "courses": courses, "totalCredits": total, "reason": reason})
    store.put_plan(user_id, new_id, out.model_dump_json())
    return out


def fits(base: list[Course], course: Course) -> bool:
    if any(c.code == course.code for c in base):
        return False
    return verify_plan([*base, course], 0, 99).valid


def kind(category: str, code: str) -> str:
    """본전공 / 2전공 / 타과 / 교양 for one line of a plan."""
    if category.startswith("2전공"):
        return "2전공"
    if category.startswith("타과"):
        return "타과"
    if is_general_education(code) or code.startswith("DAS") or not category.startswith(("전공", "실험")):
        return "교양"
    return "본전공"


def base_courses(plan: T.TimetablePlan, index: dict[str, Course], resolve: Callable[[str], Course | None]) -> list:
    out = []
    for c in plan.courses:
        found = index.get(c.courseId) or resolve(c.courseId)
        if found is None:
            found = Course(
                course_id=c.courseId, code=c.courseCode, name=c.courseName, credits=c.credits, category=c.category,
                schedule=tuple((s.day, s.startPeriod, s.endPeriod) for s in c.schedule), section=c.section,
            )  # fmt: skip
        out.append(found)
    return out
