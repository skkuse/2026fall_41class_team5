from app.features.timetable import commute
from app.features.timetable.models import Course


def _c(cid, *days):
    return Course(
        course_id=cid, code=cid, section="01", name=cid, credits=3, category="전공", professor=None,
        schedule=tuple((d, 1, 2) for d in days),
    )  # fmt: skip


def test_attendance_days_ordered_and_unique():
    assert commute.attendance_days([_c("a", "WED", "MON"), _c("b", "MON")]) == ["MON", "WED"]


def test_course_without_times_adds_no_day():
    assert commute.attendance_days([_c("a")]) == []


def test_summary_line():
    assert commute.summary(18, "프랑스어문학과", ["MON", "TUE"]) == "18학점 · 프랑스어문학과 포함 · 2일 등교"


def test_basis_never_doubles_minutes(monkeypatch):
    monkeypatch.setattr(commute, "commute_minutes", lambda _u: ("commute", 45))
    text = commute.basis("u", ["MON", "TUE"])
    assert "45분(편도/왕복 미확인) × 2일" in text and "90" not in text


def test_basis_missing_minutes_and_dorm(monkeypatch):
    monkeypatch.setattr(commute, "commute_minutes", lambda _u: ("commute", None))
    assert "입력되지 않아" in commute.basis("u", ["MON"])
    monkeypatch.setattr(commute, "commute_minutes", lambda _u: ("dorm", None))
    assert commute.basis("u", ["MON"]) is None


def test_campus_note_does_not_reuse_commute_as_travel_time():
    assert "확인 필요" in commute.CAMPUS_NOTE and "캠퍼스 간 이동시간으로 쓰지 않아요" in commute.CAMPUS_NOTE
