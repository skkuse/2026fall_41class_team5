"""Ask Campus "그 과목은 꼭 넣고": a required course is a hard constraint of the solver (CP-SAT and DFS)."""

import pytest

from app.features.timetable import solver as S
from app.features.timetable.models import Course, Infeasible, SolverRequest


def _c(cid, code, category, day, tier="home"):
    return Course(cid, code, cid, 3.0, category, ((day, 1, 2),), tier=tier)


POOL = [
    _c("ge1", "GE1", "고전·명저", "MON", "ge"),
    _c("ge2", "GE2", "창의", "TUE", "ge"),
    _c("ge3", "GE3", "글로벌", "WED", "ge"),
    _c("alg-41", "SWE2016", "전공코어", "THU"),
    _c("alg-42", "SWE2016", "전공코어", "FRI"),
]


@pytest.mark.parametrize("cpsat", [True, False])
def test_required_course_is_in_every_plan_even_when_general_is_preferred(monkeypatch, cpsat):
    monkeypatch.setattr(S, "use_cpsat", lambda: cpsat)
    req = SolverRequest(min_credits=9, max_credits=9, prefer_general=True, required_codes=frozenset({"SWE2016"}))
    plans = S.solve(POOL, req)
    assert plans and all("SWE2016" in {c.code for c in p.courses} for p in plans)


@pytest.mark.parametrize("cpsat", [True, False])
def test_free_day_keeps_the_other_section(monkeypatch, cpsat):
    monkeypatch.setattr(S, "use_cpsat", lambda: cpsat)
    req = SolverRequest(min_credits=9, max_credits=9, free_days=("FRI",), required_codes=frozenset({"SWE2016"}))
    for plan in S.solve(POOL, req):
        assert "alg-41" in {c.course_id for c in plan.courses}


def test_every_section_blocked_names_the_course_and_the_condition():
    req = SolverRequest(min_credits=6, max_credits=9, free_days=("THU", "FRI"), required_codes=frozenset({"SWE2016"}))
    with pytest.raises(Infeasible) as err:
        S.solve(POOL, req)
    assert any("SWE2016" in c and "free" in c.lower() for c in err.value.conflicts)


def test_not_offered_is_reported():
    req = SolverRequest(min_credits=6, max_credits=9, required_codes=frozenset({"SWE9999"}))
    with pytest.raises(Infeasible) as err:
        S.solve(POOL, req)
    assert any("SWE9999" in c and "not offered" in c for c in err.value.conflicts)
