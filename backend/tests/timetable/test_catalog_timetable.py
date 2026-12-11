import pytest
from fastapi.testclient import TestClient

from app import services
from app.features.memory import db
from app.features.timetable import catalog_source
from app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "t.sqlite"))
    services.reset_cache()
    db.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


H = {"X-Dev-User": "tt-a"}
REQ = {"semester": "2027-1", "request": "", "residence": "commute", "conditions": {"minCredits": 6, "maxCredits": 9}}


def test_pool_keeps_real_clock_times_and_excludes_weekends(tiny_catalog):
    pool = catalog_source.load_pool("소프트웨어학과")
    by_id = {c.course_id: c for c in pool.courses}
    assert by_id["4"].schedule == (("FRI", 1, 2),) and by_id["4"].times == (("FRI", 540, 705),)
    assert by_id["1"].schedule == (("MON", 1, 1), ("WED", 1, 1))
    assert by_id["5"].times == (("TUE", 1080, 1245),) and by_id["5"].schedule == (("TUE", 7, 8),)
    assert by_id["6"].times == (("WED", 540, 590),) and by_id["6"].schedule == (("WED", 1, 1),)
    assert "8" not in by_id  # Saturday
    assert pool.irregular == 1 and pool.total == 8
    assert by_id["7"].category == "교양" and by_id["1"].category == "전공심화"


def test_generate_uses_real_catalog_with_label(client, tiny_catalog):
    body = client.post("/api/v1/timetables/generate", headers=H, json=REQ).json()
    assert body["status"] == "ok"
    codes = {c["courseCode"] for p in body["plans"] for c in p["courses"]}
    assert codes <= {"TST1001", "TST1002", "TST1003", "TST1004", "TST1005", "TST1006", "GETS001"}
    notes = " ".join(body["parsedConditions"]["notes"])
    assert "(source: real:fixture;" in notes and "predicted-from: 2026-2" in notes
    assert "실제 2027-1 개설 강의가 아니에요" in notes and "irregular time" in notes and "1개" in notes
    first = body["plans"][0]["courses"][0]
    assert first["section"] in {"01"} and first["classroom"] == "12345"


def test_selected_catalog_semester_is_not_called_a_prediction(client, tiny_catalog):
    body = client.post("/api/v1/timetables/generate", headers=H, json={**REQ, "semester": "2026-2"}).json()
    notes = " ".join(body["parsedConditions"]["notes"])
    assert "2026-2 카탈로그 기준" in notes and "예상" not in notes


def test_generate_falls_back_to_synthetic_when_catalog_absent(client, no_catalog):
    body = client.post("/api/v1/timetables/generate", headers=H, json=REQ).json()
    assert body["status"] == "ok"
    assert {c["courseCode"] for p in body["plans"] for c in p["courses"]} <= {
        "SWE3011",
        "SWE3002",
        "SWE2015",
        "GEC1002",
        "GEC1001",
    }
    assert "카탈로그 미적재" in " ".join(body["parsedConditions"]["notes"]) and "synthetic" in " ".join(
        body["parsedConditions"]["notes"]
    )


def test_free_day_and_completed_courses_respected_on_catalog(client, tiny_catalog):
    client.put(
        "/api/v1/completed-courses",
        headers=H,
        json={
            "courses": [
                {
                    "courseCode": "TST1001",
                    "courseName": "인공지능개론",
                    "credits": 3,
                    "category": "전공일반",
                    "area": "전공",
                    "semester": "2026-1",
                    "source": "text",
                }
            ]
        },
    )
    req = {**REQ, "conditions": {"minCredits": 6, "maxCredits": 9, "freeDays": ["FRI"]}}
    body = client.post("/api/v1/timetables/generate", headers=H, json=req).json()
    for plan in body["plans"]:
        for c in plan["courses"]:
            assert c["courseCode"] not in {"TST1001", "TST1004"}


def test_scale_solver_is_fast_and_conflict_free():
    import time

    from app.features.timetable.models import Course, SolverRequest
    from app.features.timetable.solver import solve
    from app.features.timetable.verifier import verify_plan

    days = ["MON", "TUE", "WED", "THU", "FRI"]
    pool = [Course(str(i), f"C{i // 3:04d}", f"과목{i}", 3, "전공일반" if i % 2 else "교양",
                   ((days[i % 5], 1 + i % 6, 1 + i % 6), (days[(i + 2) % 5], 1 + i % 6, 1 + i % 6))) for i in range(2500)]  # fmt: skip
    start = time.monotonic()
    plans = solve(pool, SolverRequest(min_credits=12, max_credits=18))
    assert time.monotonic() - start < 10
    assert 1 <= len(plans) <= 3
    assert all(verify_plan(p.courses, 12, 18).valid for p in plans)
    assert solve(pool, SolverRequest(min_credits=12, max_credits=18)) == plans


def test_minute_overlap_decides_conflicts_not_periods(monkeypatch):
    from app.features.timetable import cpsat, solver
    from app.features.timetable.models import Course, SolverRequest

    a = Course("a", "A1", "a", 3, "전공심화", (("MON", 1, 1),), times=(("MON", 540, 590),))  # 09:00-09:50
    b = Course("b", "B1", "b", 3, "전공심화", (("MON", 1, 1),), times=(("MON", 600, 650),))  # 10:00-10:50
    c = Course("c", "C1", "c", 3, "전공심화", (("MON", 1, 1),), times=(("MON", 570, 645),))  # 09:30-10:45
    assert not solver._conflicts(a, b) and solver._conflicts(a, c) and solver._conflicts(b, c)
    request = SolverRequest(min_credits=6, max_credits=6)
    monkeypatch.setenv("CP_SOLVER", "dfs")  # the fallback engine (CI has no ortools)
    assert {x.code for x in solver.solve([a, b, c], request)[0].courses} == {"A1", "B1"}
    if cpsat.available():
        plans = cpsat.solve([a, b, c], request, 6, lambda _: 1, 2.0)
        assert plans is not None and {x.code for x in plans[0].courses} == {"A1", "B1"}
    lunch = Course("l", "L1", "l", 3, "전공심화", (("TUE", 3, 3),), times=(("TUE", 750, 800),))  # 12:30-13:20
    assert solver._blocked(lunch, SolverRequest(keep_lunch=True))
