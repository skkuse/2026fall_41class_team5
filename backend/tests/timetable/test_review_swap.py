"""Review evidence scope (same professor / other professor / none, low sample) and one-course swaps.
Synthetic sections; review statistics are stubbed (no review text anywhere)."""

import pytest

from app.contracts import timetable as T
from app.contracts.common import Slot
from app.errors import ApiError
from app.features.memory import db
from app.features.reviews import service as reviews
from app.features.timetable import review_swap, store
from app.features.timetable.models import Course


def course(cid, code, prof, lecture, day="MON", start=1, end=2, credits=3.0):
    return Course(
        course_id=cid, code=code, name=f"과목{code}", credits=credits, category="전공",
        schedule=((day, start, end),), section=cid[-2:], professor=prof, lecture_id=lecture,
    )  # fmt: skip


STATS = {
    "L-kim": {"professor": "김교수", "review_count": 40, "first_semester": "2019-1", "latest_semester": "2026-2",
              "mean_rating": 4.1, "keyword_mention_share": {"team_project": 0.05, "assignment": 0.3}},
    "L-lee": {"professor": "이교수", "review_count": 3, "first_semester": "2025-2", "latest_semester": "2026-2",
              "mean_rating": 3.0, "keyword_mention_share": {"team_project": 0.6}},
    "L-mismatch": {"professor": "다른교수", "review_count": 20, "first_semester": "2020-1", "latest_semester": "2026-2"},
}  # fmt: skip

POOL = [
    course("A-41", "SWE1", "김교수", "L-kim", "MON", 1, 2),
    course("A-42", "SWE1", "이교수", "L-lee", "TUE", 1, 2),
    course("A-43", "SWE1", "박교수", None, "WED", 1, 2),
    course("B-41", "SWE2", "최교수", "L-mismatch", "TUE", 1, 2),
    course("C-41", "SWE3", "정교수", None, "THU", 1, 2),
]


@pytest.fixture(autouse=True)
def stubbed(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_DB", str(tmp_path / "swap.db"))
    db.reset()
    monkeypatch.setattr(reviews, "stats_for", lambda lid: STATS.get(lid))
    monkeypatch.setattr(reviews, "summarize", lambda lid: None)
    yield
    db.reset()


def by(cid):
    return next(c for c in POOL if c.course_id == cid)


def test_scope_same_professor_with_semesters_and_sample():
    ev = review_swap.evidence(by("A-41"), POOL)
    assert ev["scope"] == "same_professor"
    assert ev["own"]["reviewCount"] == 40 and ev["own"]["semesters"] == "2019-1~2026-2" and not ev["own"]["lowSample"]
    assert ev["otherProfessors"] == [{"professor": "이교수", "reviewCount": 3}]
    assert review_swap.evidence(by("A-42"), POOL)["own"]["lowSample"]


def test_other_professor_is_reference_only_and_none_is_not_a_score():
    ev = review_swap.evidence(by("A-43"), POOL)
    assert ev["scope"] == "other_professor" and ev["own"] is None and ev["summary"] is None
    assert {o["professor"] for o in ev["otherProfessors"]} == {"김교수", "이교수"}
    assert review_swap.evidence(by("C-41"), POOL)["scope"] == "none"


def test_professor_mismatch_on_the_lecture_id_is_not_evidence():
    assert review_swap.evidence(by("B-41"), POOL)["scope"] == "none"


def _stored_plan(user="u"):
    courses = [by("A-41"), by("B-41"), by("C-41")]
    [tid] = store.replace_plans(user, "2026-2", [object()], "2026-12-09T00:00:00+09:00")
    plan = T.TimetablePlan(
        timetableId=tid, totalCredits=9, reason="r",
        courses=[T.TimetableCourse(courseId=c.course_id, courseCode=c.code, section=c.section, courseName=c.name,
                                   credits=c.credits, category="전공", reason="x",
                                   schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in c.schedule])
                 for c in courses],
        graduationStatus=[],
    )  # fmt: skip
    store.put_plan(user, tid, plan.model_dump_json())
    return tid


def test_alternatives_mark_conflicts():
    tid = _stored_plan()
    alts = {a["courseId"]: a for a in review_swap.alternatives("u", tid, "A-41", POOL)["alternatives"]}
    assert set(alts) == {"A-42", "A-43"}
    assert not alts["A-42"]["fits"] and alts["A-42"]["why"]  # Tuesday 1-2 overlaps SWE2
    assert alts["A-43"]["fits"]


def test_swap_keeps_other_courses_and_stores_a_new_plan():
    tid = _stored_plan()
    out = review_swap.swap("u", tid, "A-41", "A-43", POOL)
    ids = [c["courseId"] for c in out["plan"]["courses"]]
    assert ids == ["A-43", "B-41", "C-41"]
    assert out["plan"]["timetableId"] != tid and store.get_plan("u", out["plan"]["timetableId"]) is not None
    assert store.get_plan("u", tid) is not None  # the original candidate stays
    assert out["change"]["from"]["professor"] == "김교수" and out["change"]["to"]["professor"] == "박교수"


def test_swap_refuses_conflicts_other_courses_and_other_users():
    tid = _stored_plan()
    with pytest.raises(ApiError) as e:
        review_swap.swap("u", tid, "A-41", "A-42", POOL)
    assert e.value.status == 409
    with pytest.raises(ApiError) as e:
        review_swap.swap("u", tid, "A-41", "C-41", POOL)
    assert e.value.status == 422
    with pytest.raises(ApiError) as e:
        review_swap.swap("intruder", tid, "A-41", "A-43", POOL)
    assert e.value.status == 404


def test_brief_carries_mention_counts_split_and_recency():
    row = {"professor": "김교수", "review_count": 12, "first_semester": "2019-1", "latest_semester": "2024-2",
           "keyword_mention_share": {"team_project": 0.58}, "keyword_mentions": {"team_project": 7},
           "rating_histogram": {"1": 4, "5": 6}}  # fmt: skip
    brief = review_swap._brief(row)
    team = next(m for m in brief["mentions"] if m["key"] == "team_project")
    assert team["count"] == 7 and next(m for m in brief["mentions"] if m["key"] == "exam")["count"] == 0
    assert review_swap._brief({**row, "keyword_mentions": {}})["mentions"][0]["count"] is None  # share-only export
    assert brief["split"] is True and brief["recent"] is False
