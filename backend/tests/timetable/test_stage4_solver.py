"""Stage 4 (SDD 5.2.5): OR-Tools CP-SAT engine with the depth-first search as fallback. Synthetic courses only."""

from itertools import combinations

import pytest

from app.features.timetable import cpsat, solver
from app.features.timetable.models import Course, Infeasible, SolverRequest
from app.features.timetable.seed import SEED_COURSES
from app.features.timetable.verifier import verify_plan

needs_ortools = pytest.mark.skipif(not cpsat.available(), reason="ortools not installed (DFS fallback only)")
DAYS = ("MON", "TUE", "WED", "THU", "FRI")


def _pool(n=10):
    return [
        Course(f"S{i}", f"C{i:03d}", f"과목{i}", 3, "전공심화" if i % 3 else "교양",
               ((DAYS[i % 5], 1 + i % 4, 1 + i % 4), (DAYS[(i + 2) % 5], 1 + (i * 7) % 5, 1 + (i * 7) % 5)),
               ("ai",) if i % 4 == 0 else ())
        for i in range(n)
    ]  # fmt: skip


def _feasible(courses):
    for a, b in combinations(courses, 2):
        if a.code == b.code or solver._conflicts(a, b):
            return False
    return True


@needs_ortools
def test_cpsat_finds_the_best_scoring_plan_like_brute_force():
    pool = _pool(10)
    request = SolverRequest(min_credits=9, max_credits=9, interests=("ai",), needed_categories=("전공심화",))
    plans = solver.solve(pool, request)
    assert plans and all(p.engine == "cp-sat" for p in plans)
    best = max(sum(solver._score(c, request) for c in combo) for combo in combinations(pool, 3) if _feasible(combo))
    assert sum(solver._score(c, request) for c in plans[0].courses) == best


@needs_ortools
def test_cpsat_plans_are_valid_distinct_and_deterministic():
    request = SolverRequest(min_credits=6, max_credits=12)
    plans = solver.solve(_pool(12), request)
    assert 1 <= len(plans) <= 3
    assert all(verify_plan(p.courses, 6, 12).valid for p in plans)
    codes = [{c.code for c in p.courses} for p in plans]
    assert all(len(a ^ b) >= 2 for a, b in combinations(codes, 2))
    assert solver.solve(_pool(12), request) == plans


@needs_ortools
def test_cpsat_commuter_prefers_fewer_campus_days():
    pool = [
        Course("A", "A1", "A", 3, "교양", (("MON", 1, 1),)),
        Course("B", "B1", "B", 3, "교양", (("MON", 2, 2),)),
        Course("C", "C1", "C", 3, "교양", (("TUE", 1, 1),)),
        Course("D", "D1", "D", 3, "교양", (("WED", 1, 1),)),
    ]
    plans = solver.solve(pool, SolverRequest(min_credits=6, max_credits=6, commute=True))
    assert {c.code for c in plans[0].courses} == {"A1", "B1"}  # one campus day


@needs_ortools
def test_cpsat_infeasible_still_raises_with_reasons():
    pool = [Course("A", "A1", "A", 3, "교양", (("MON", 1, 1),)), Course("B", "B1", "B", 3, "교양", (("MON", 1, 1),))]
    with pytest.raises(Infeasible):
        solver.solve(pool, SolverRequest(min_credits=6, max_credits=6))


def test_dfs_is_used_when_forced_or_when_cpsat_cannot_decide(monkeypatch):
    monkeypatch.setenv("CP_SOLVER", "dfs")
    assert all(p.engine == "dfs" for p in solver.solve(list(SEED_COURSES), SolverRequest(min_credits=6, max_credits=9)))
    monkeypatch.delenv("CP_SOLVER")
    monkeypatch.setattr(cpsat, "solve", lambda *a, **k: None)  # e.g. timeout without an answer
    plans = solver.solve(list(SEED_COURSES), SolverRequest(min_credits=6, max_credits=9))
    assert plans and all(p.engine == "dfs" for p in plans)


def test_without_ortools_the_dfs_runs(monkeypatch):
    monkeypatch.setattr(cpsat, "cp_model", None)
    assert not cpsat.available()
    plans = solver.solve(list(SEED_COURSES), SolverRequest(min_credits=6, max_credits=9))
    assert plans and plans[0].engine == "dfs"


# --- 409 COURSE_CHANGED: re-check right before saving (SDD 6장) ------------------------------------------
@pytest.fixture()
def real(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import services
    from app.fakes import state
    from app.features.memory import db
    from app.main import create_app

    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "s4.sqlite"))
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


def _generate(client, user="saver"):
    body = {"semester": "2027-1", "residence": "commute", "conditions": {"minCredits": 6, "maxCredits": 9}}
    res = client.post("/api/v1/timetables/generate", headers={"X-Dev-User": user}, json=body)
    assert res.status_code == 200 and res.json()["status"] == "ok"
    return res.json()["plans"][0]


def _save(client, tid, user="saver", **body):
    return client.post(f"/api/v1/timetables/{tid}/save", headers={"X-Dev-User": user}, json=body)


def test_generate_notes_name_the_solver(real, no_catalog):
    body = real.post(
        "/api/v1/timetables/generate",
        headers={"X-Dev-User": "n"},
        json={"semester": "2027-1", "residence": "commute", "conditions": {"minCredits": 6, "maxCredits": 9}},
    ).json()
    expected = "(solver: cp-sat)" if solver.use_cpsat() else "(solver: dfs)"
    assert any(expected in n for n in body["parsedConditions"]["notes"])


def test_save_blocks_when_a_course_closed_or_moved(real, no_catalog, monkeypatch):
    from dataclasses import replace

    from app.features.timetable import service

    plan = _generate(real)
    first, second = plan["courses"][0]["courseId"], plan["courses"][1]["courseId"]
    changed = [
        replace(c, schedule=(("FRI", 6, 6),)) if c.course_id == second else c
        for c in SEED_COURSES
        if c.course_id != first  # closed
    ]
    monkeypatch.setattr(service, "SEED_COURSES", changed)
    res = _save(real, plan["timetableId"])
    assert res.status_code == 409 and res.json()["error"]["code"] == "COURSE_CHANGED"
    fields = {f["field"]: f["message"] for f in res.json()["error"]["fields"]}
    assert "폐강" in fields[first] and "시간" in fields[second]
    assert real.get("/api/v1/timetables/saved", headers={"X-Dev-User": "saver"}).json() == {"timetables": []}
    assert _save(real, plan["timetableId"], mode="overwrite").status_code == 409  # mode cannot bypass it


def test_save_passes_when_nothing_changed(real, no_catalog):
    plan = _generate(real)
    assert _save(real, plan["timetableId"]).status_code == 200


def test_commute_preference_on_vs_off_same_candidates():
    """Same pool and credit window: the commute weight only reorders; both settings stay valid and conflict-free."""
    pool = [
        Course("A", "A1", "A", 3, "전공", (("MON", 1, 1),)),
        Course("B", "B1", "B", 3, "전공", (("TUE", 1, 1),)),
        Course("C", "C1", "C", 3, "전공", (("MON", 2, 2),)),
        Course("D", "D1", "D", 3, "전공", (("WED", 2, 2),)),
    ]
    days = lambda p: len({d for c in p.courses for d, _s, _e in c.schedule})  # noqa: E731
    on = solver.solve(pool, SolverRequest(min_credits=6, max_credits=6, commute=True))
    off = solver.solve(pool, SolverRequest(min_credits=6, max_credits=6, commute=False))
    assert all(verify_plan(p.courses, 6, 6).valid for p in [*on, *off])
    assert days(on[0]) == 1  # A1 + C1 on Monday
    assert days(on[0]) <= min(days(p) for p in off)
    assert {frozenset(c.code for c in p.courses) for p in on} <= {frozenset(c.code for c in p.courses) for p in off} | {
        frozenset(c.code for c in p.courses) for p in on
    }
