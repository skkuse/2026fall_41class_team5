"""Saving a plan that contains another department's section must not call it 'closed' (browser-found regression)."""

from app.contracts import timetable as T
from app.features.timetable import cross_major
from app.features.timetable.models import Course
from app.features.timetable.service import Service


def _plan(course: Course) -> T.TimetablePlan:
    line = T.TimetableCourse(
        courseId=course.course_id, courseCode=course.code, courseName=course.name, section=course.section,
        credits=course.credits, category=course.category, reason="",
        schedule=[T.Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in course.schedule],
    )  # fmt: skip
    return T.TimetablePlan(timetableId=1, totalCredits=course.credits, courses=[line], reason="", graduationStatus=[])


def test_other_department_section_is_checked_against_catalog(monkeypatch):
    foreign = Course("F1", "FRE2023", "DELF", 3, "타과", (("TUE", 1, 2),), section="01")
    svc = Service()
    monkeypatch.setattr(svc, "_pool", lambda *_a, **_k: ([], None, []))
    monkeypatch.setattr("app.features.timetable.service._profile", lambda _u: {"department": "소프트웨어학과"})
    monkeypatch.setattr(cross_major, "with_sections_of", lambda pool, ids: [*pool, foreign])
    assert svc._changed_courses("u", "2026-2", _plan(foreign)) == []


def test_really_missing_section_is_still_reported(monkeypatch):
    foreign = Course("F1", "FRE2023", "DELF", 3, "타과", (("TUE", 1, 2),), section="01")
    svc = Service()
    monkeypatch.setattr(svc, "_pool", lambda *_a, **_k: ([], None, []))
    monkeypatch.setattr("app.features.timetable.service._profile", lambda _u: {})
    monkeypatch.setattr(cross_major, "with_sections_of", lambda pool, ids: pool)
    assert len(svc._changed_courses("u", "2026-2", _plan(foreign))) == 1
