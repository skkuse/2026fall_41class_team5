import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.main import create_app

REQ = {"semester": "2027-1", "request": "", "residence": "commute", "conditions": {"minCredits": 6, "maxCredits": 9}}


def h(user):
    return {"X-Dev-User": user}


def boot(db_path):
    services.reset_cache()
    db.reset()
    state.reset()
    return TestClient(create_app())


@pytest.fixture()
def db_path(tmp_path, monkeypatch, no_catalog):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "p.sqlite"))
    yield tmp_path / "p.sqlite"
    services.reset_cache()
    db.reset()


def generate(client, user):
    return client.post("/api/v1/timetables/generate", headers=h(user), json=REQ).json()["plans"]


def test_saved_timetable_survives_restart_and_stays_per_user(db_path):
    with boot(db_path) as c:
        plans = generate(c, "u1")
        assert c.post(f"/api/v1/timetables/{plans[0]['timetableId']}/save", headers=h("u1"), json={}).status_code == 200
        before = c.get("/api/v1/timetables/saved", headers=h("u1")).json()
    with boot(db_path) as c2:
        after = c2.get("/api/v1/timetables/saved", headers=h("u1")).json()
        assert after == before and len(after["timetables"]) == 1
        assert c2.get("/api/v1/timetables/saved", headers=h("u2")).json() == {"timetables": []}
        # the generated plan itself also survived: saving again with a mode works after restart
        tid = plans[0]["timetableId"]
        assert c2.post(f"/api/v1/timetables/{tid}/save", headers=h("u1"), json={"mode": "append"}).status_code == 200
        assert len(c2.get("/api/v1/timetables/saved", headers=h("u1")).json()["timetables"]) == 2


def test_overwrite_conflict_and_idor(db_path):
    with boot(db_path) as c:
        a, b = generate(c, "u1"), generate(c, "u2")
        tid = a[0]["timetableId"]
        assert c.post(f"/api/v1/timetables/{tid}/save", headers=h("u1"), json={}).status_code == 200
        again = c.post(f"/api/v1/timetables/{tid}/save", headers=h("u1"), json={})
        assert again.status_code == 409 and again.json()["error"]["code"] == "SAVED_TIMETABLE_EXISTS"
        assert c.post(f"/api/v1/timetables/{tid}/save", headers=h("u1"), json={"mode": "overwrite"}).status_code == 200
        assert len(c.get("/api/v1/timetables/saved", headers=h("u1")).json()["timetables"]) == 1
        # u2 cannot save u1's plan id, and u1 cannot save u2's
        assert c.post(f"/api/v1/timetables/{tid}/save", headers=h("u2"), json={}).status_code == 404
        assert c.post(f"/api/v1/timetables/{b[0]['timetableId']}/save", headers=h("u1"), json={}).status_code == 404
        assert c.get("/api/v1/timetables/saved", headers=h("u2")).json() == {"timetables": []}
        assert c.post("/api/v1/timetables/999999/save", headers=h("u1"), json={}).status_code == 404


def test_regenerate_invalidates_old_plan_ids(db_path):
    with boot(db_path) as c:
        old = generate(c, "u1")[0]["timetableId"]
        generate(c, "u1")
        assert c.post(f"/api/v1/timetables/{old}/save", headers=h("u1"), json={}).status_code == 404
