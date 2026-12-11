from app.features.timetable.conditions import parse_conditions
from app.features.timetable.graduation import GraduationChecker
from app.features.timetable.models import Course, SolverRequest
from app.features.timetable.solver import Infeasible, solve
from app.features.timetable.verifier import verify_plan

COURSES = [
    Course("A", "AI101", "인공지능개론", 3, "전공선택", (("MON", 1, 2), ("WED", 1, 2)), ("ai",)),
    Course(
        "B",
        "SE101",
        "소프트웨어공학",
        3,
        "전공필수",
        (("TUE", 4, 5), ("THU", 4, 5)),
        ("software",),
    ),
    Course("C", "DS101", "자료구조", 3, "전공필수", (("MON", 5, 6), ("WED", 5, 6)), ("data",)),
    Course("D", "WR101", "글쓰기", 3, "교양필수", (("FRI", 1, 2),), ("writing",)),
]


def test_conditions_parse_interest_free_day_lunch_and_notes():
    parsed = parse_conditions("AI 수업 듣고 싶고, 금요일은 공강이고 점심은 비워줘")
    assert "ai" in parsed.interests
    assert parsed.freeDays == ["FRI"]
    assert parsed.keepLunch is True
    assert parsed.notes == []


def test_solver_returns_deterministic_non_overlapping_plans():
    request = SolverRequest(min_credits=6, max_credits=6, free_days=("FRI",), keep_lunch=True)
    first = solve(COURSES, request)
    second = solve(COURSES, request)
    assert first == second
    assert 1 <= len(first) <= 3
    assert all(not _overlap(plan) for plan in first)


def test_solver_reports_infeasible_with_actionable_suggestion():
    try:
        solve(COURSES, SolverRequest(min_credits=12, max_credits=12, free_days=("MON", "TUE", "WED", "THU", "FRI")))
    except Infeasible as exc:
        assert exc.conflicts and exc.suggestions[0].change
    else:
        raise AssertionError("expected infeasible request")


def test_graduation_checker_reports_remaining_and_planned_credits():
    checker = GraduationChecker({"전공필수": 6, "교양필수": 3})
    status = checker.check(completed={"전공필수": 3}, planned=[COURSES[1], COURSES[3]])
    assert [(item.category, item.completed, item.planned, item.required) for item in status] == [
        ("전공필수", 3, 3, 6),
        ("교양필수", 0, 3, 3),
    ]


def test_verifier_rejects_conflicting_raw_plan():
    plan = [COURSES[0], Course("X", "X101", "충돌", 3, "전공선택", (("MON", 2, 3),), ())]
    result = verify_plan(plan, min_credits=0, max_credits=24)
    assert result.valid is False
    assert any("overlap" in error for error in result.errors)


def _overlap(plan):
    slots = []
    for course in plan:
        for day, start, end in course.schedule:
            slots.append((day, start, end))
    for i, (day, start, end) in enumerate(slots):
        for other_day, other_start, other_end in slots[i + 1 :]:
            if day == other_day and max(start, other_start) < min(end, other_end):
                return True
    return False


def test_period_conflicts_overlap_but_adjacent_periods_are_allowed():
    overlap = Course("X", "X101", "겹침", 3, "전공선택", (("MON", 2, 3),), ())
    adjacent = Course("Y", "Y101", "인접", 3, "전공선택", (("MON", 3, 4),), ())
    assert verify_plan([COURSES[0], overlap]).valid is False
    assert verify_plan([COURSES[0], adjacent]).valid is True
