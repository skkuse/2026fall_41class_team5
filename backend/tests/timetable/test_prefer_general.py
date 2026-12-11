"""'교양 위주' (Ask Campus timetable chat): the solver may weight general-education sections first."""

from app.features.timetable.models import Course, SolverRequest
from app.features.timetable.solver import solve


def _c(cid: str, category: str, day: str, tier: str = "home") -> Course:
    return Course(cid, cid.upper(), cid, 3.0, category, ((day, 1, 2),), tier=tier)


POOL = [
    _c("maj1", "전공코어", "MON"),
    _c("maj2", "전공심화", "TUE"),
    _c("ge1", "고전·명저", "WED", tier="ge"),
    _c("ge2", "창의", "THU", tier="ge"),
]


def _ge_credits(plan) -> float:
    return sum(c.credits for c in plan.courses if c.tier == "ge")


def test_default_still_prefers_major_sections():
    best = solve(POOL, SolverRequest(min_credits=6, max_credits=6))[0]
    assert _ge_credits(best) == 0


def test_prefer_general_puts_general_education_first():
    best = solve(POOL, SolverRequest(min_credits=6, max_credits=6, prefer_general=True))[0]
    assert _ge_credits(best) == 6


def test_prefer_general_favours_full_credit_courses_over_one_credit_fillers():
    pool = [
        Course("ge3", "GE3", "ge3", 3.0, "성균교양", (("WED", 1, 2),), tier="ge"),
        *(
            Course(f"f{i}", f"F{i}", f"f{i}", 1.0, "성균교양", ((d, 3, 3),), tier="ge")
            for i, d in enumerate("MON TUE THU".split())
        ),
    ]
    best = solve(pool, SolverRequest(min_credits=3, max_credits=3, prefer_general=True))[0]
    assert [c.course_id for c in best.courses] == ["ge3"]


def test_prefer_general_takes_one_course_per_general_area():
    pool = [
        Course(f"w{i}", f"GEDW00{i}", f"w{i}", 2.0, "소통과사고", ((d, 1, 2),), tier="ge")
        for i, d in enumerate(["MON", "TUE", "WED"], 1)
    ] + [
        Course("c1", "GEDC001", "c1", 3.0, "창의", (("THU", 1, 2),), tier="ge"),
        Course("m1", "SWE2016", "m1", 3.0, "전공심화", (("THU", 3, 4),)),
    ]
    for plan in solve(pool, SolverRequest(min_credits=8, max_credits=8, prefer_general=True)):
        areas = [c.category for c in plan.courses if c.tier == "ge"]
        assert len(areas) == len(set(areas))
