"""What the stored reviews of one catalog section say about exams, assignments, team projects, attendance and
teaching style (beta, rules only, CON-005). Counts only: review text never reaches the app.

Evidence rule (same as review_swap): only reviews of the same course AND the same professor count for a section.
Another professor's reviews are a course reference (a count, never content). "No review mentions X" is reported as
"not mentioned" - never as "no exam" or "light assignments". The current term (the catalog's) is kept apart from the
past semesters the reviews come from, and no official syllabus is linked yet, so none is claimed.
"""

from __future__ import annotations

from app.features.reviews import service as reviews

from . import review_swap
from .models import Course

CURRENT_TERM = "2026-2"
LOW_SAMPLE = review_swap.LOW_SAMPLE
EXCERPT_NOTE = "후기 원문과 발췌는 앱에 두지 않아요. 같은 교수 후기에서 센 건수와 학기만 보여 줘요."
SYLLABUS_NOTE = "공식 강의계획서는 아직 연결되지 않아 이번 학기 공식 정보는 확인되지 않았어요."

# topic -> (label, tag keys of keyword_mentions, [(cue key or tag key, fact label)])
TOPICS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "exam": ("시험", "exam", [
        ("exam_essay", "서술형"), ("exam_mcq", "객관식"), ("exam_openbook", "오픈북·자료 참고"),
        ("exam_none_said", "시험 없음·대체 언급"),
    ]),
    "assignment": ("과제", "assignment", [
        ("assignment_many", "'많다·부담' 표현"), ("assignment_few", "'적다·없다' 표현"),
    ]),
    "team_project": ("팀플", "team_project", []),
    "attendance": ("출석", "attendance", [
        ("attendance_strict", "'엄격·확인' 표현"), ("attendance_lenient", "'자유·안 부름' 표현"),
    ]),
    "method": ("수업 방식", "", [
        ("practice_lab", "실습·코딩"), ("presentation", "발표"), ("discussion", "토론"),
        ("online_lecture", "온라인·녹화"), ("quiz", "퀴즈"),
    ]),
}  # fmt: skip
ORDER = ("exam", "assignment", "team_project", "attendance", "method")


def _count(row: dict, key: str) -> int:
    return int((row.get("keyword_mentions") or {}).get(key) or (row.get("cue_mentions") or {}).get(key) or 0)


def _semesters(row: dict, keys: list[str]) -> list[dict]:
    by = row.get("mentions_by_semester") or {}
    totals = row.get("reviews_by_semester") or {}
    merged: dict[str, int] = {}
    for key in keys:
        for sem, n in (by.get(key) or {}).items():
            merged[sem] = max(merged.get(sem, 0), int(n))  # a review can mention several cues: use the largest, no sum
    return [
        {"semester": sem, "mentioned": n, "reviews": int(totals.get(sem) or 0), "current": sem == CURRENT_TERM}
        for sem, n in sorted(merged.items())
    ]


def topic(row: dict, name: str) -> dict:
    label, tag, cues = TOPICS[name]
    n = int(row.get("review_count") or 0)
    facts = [{"key": k, "label": lab, "count": _count(row, k)} for k, lab in cues if _count(row, k)]
    mentioned = _count(row, tag) if tag else max([f["count"] for f in facts] or [0])
    keys = ([tag] if tag else []) + [k for k, _ in cues]
    return {
        "key": name,
        "label": label,
        "reviews": n,
        "mentioned": min(mentioned, n),
        "status": "evidence" if mentioned else "not_mentioned",
        "facts": facts,
        "bySemester": _semesters(row, keys),
    }


def caveats(row: dict, topics: list[dict]) -> list[str]:
    out = []
    n = int(row.get("review_count") or 0)
    if n < LOW_SAMPLE:
        out.append(f"후기가 {LOW_SAMPLE}건 미만이라 참고만 해 주세요.")
    latest = str(row.get("latest_semester") or "")
    if latest and latest < review_swap.RECENT_FROM:
        out.append(f"{review_swap.RECENT_FROM} 이후 학기 후기가 없어 최근 상황과 다를 수 있어요.")
    hist = {str(k): int(v or 0) for k, v in (row.get("rating_histogram") or {}).items()}
    low, high = hist.get("1", 0) + hist.get("2", 0), hist.get("4", 0) + hist.get("5", 0)
    if n and low / n >= 0.25 and high / n >= 0.25:
        out.append(f"별점이 갈려요(1~2점 {low}건, 4~5점 {high}건).")
    exam = next((t for t in topics if t["key"] == "exam"), None)
    forms = [f for f in (exam or {}).get("facts", []) if f["key"] in ("exam_essay", "exam_mcq", "exam_openbook")]
    if len(forms) >= 2:
        out.append("시험 형식 언급이 서로 달라요: " + ", ".join(f"{f['label']} {f['count']}건" for f in forms) + ".")
    return out


def detail(course: Course, pool: list[Course]) -> dict:
    """Everything the review panel and the chat answer need for one section."""
    ev = review_swap.evidence(course, pool)
    out: dict = {
        "courseId": course.course_id,
        "courseCode": course.code,
        "section": course.section,
        "courseName": course.name,
        "professor": course.professor,
        "term": CURRENT_TERM,
        "scope": ev["scope"],
        "otherProfessors": ev["otherProfessors"],
        "reviewCount": 0,
        "semesters": None,
        "topics": [],
        "caveats": [],
        "excerptNote": EXCERPT_NOTE,
        "syllabusNote": SYLLABUS_NOTE,
    }
    row = review_swap._own_stats(course) if ev["scope"] == "same_professor" else None
    if row is None:
        return out
    topics = [topic(row, k) for k in ORDER]
    out.update(
        reviewCount=int(row.get("review_count") or 0),
        semesters=f"{row.get('first_semester')}~{row.get('latest_semester')}" if row.get("first_semester") else None,
        latestSemester=row.get("latest_semester"),
        meanRating=row.get("mean_rating"),
        topics=topics,
        caveats=caveats(row, topics),
        readable=int(
            row.get("review_count") or 0
        ),  # distinct review bodies stored and counted for this course+professor
    )
    return out


def stats_available() -> bool:
    return reviews.available()
