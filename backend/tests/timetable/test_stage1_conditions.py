"""Stage-1 condition inputs (FR-F5-02/05/09): avoid slots from the grid, the 500-char request limit, and the
residence asked at the first timetable when the profile has none."""

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.main import create_app
from app.shared import profile_store

H = {"X-Dev-User": "stage1"}


@pytest.fixture()
def client(tmp_path, monkeypatch, no_catalog):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "s1.sqlite"))
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


def gen(client, **body):
    req = {
        "semester": "2027-1",
        "request": "",
        "residence": "commute",
        "conditions": {"minCredits": 3, "maxCredits": 9},
    }
    req.update(body)
    return client.post("/api/v1/timetables/generate", headers=H, json=req)


def slots_of(plan):
    return [(s["day"], s["startPeriod"], s["endPeriod"]) for c in plan["courses"] for s in c["schedule"]]


def overlaps(slot, avoid):
    return slot[0] == avoid[0] and slot[1] <= avoid[2] and avoid[1] <= slot[2]


def test_avoid_slots_are_never_scheduled_and_echoed(client):
    avoid = {"day": "MON", "startPeriod": 1, "endPeriod": 1}
    res = gen(client, conditions={"minCredits": 3, "maxCredits": 9, "avoidSlots": [avoid]})
    body = res.json()
    assert res.status_code == 200 and body["status"] == "ok"
    assert body["parsedConditions"]["avoidSlots"] == [avoid]
    for plan in body["plans"]:
        assert not any(overlaps(s, ("MON", 1, 1)) for s in slots_of(plan))


def test_avoiding_every_slot_is_infeasible_with_a_reason(client):
    every = [{"day": d, "startPeriod": 1, "endPeriod": 6} for d in ("MON", "TUE", "WED", "THU", "FRI")]
    body = gen(client, conditions={"minCredits": 3, "maxCredits": 9, "avoidSlots": every}).json()
    assert body["status"] == "infeasible"
    assert body["failure"]["conflicts"]


def test_request_text_is_limited_to_500_chars(client):
    assert gen(client, request="가" * 500).status_code == 200
    res = gen(client, request="가" * 501)
    assert res.status_code == 400 and res.json()["error"]["code"] == "VALIDATION_ERROR"
    assert any(f["field"].endswith("request") for f in res.json()["error"]["fields"])


def test_residence_is_required_once_then_saved_to_profile(client):
    missing = gen(client, residence=None)
    assert missing.status_code == 400
    assert missing.json()["error"]["fields"][0]["field"] == "residence"
    assert gen(client, residence="dorm").status_code == 200
    assert profile_store.get("stage1").residence == "dorm"
    # afterwards the profile value is enough and a later request does not overwrite it
    assert gen(client, residence=None).status_code == 200
    gen(client, residence="commute")
    assert profile_store.get("stage1").residence == "dorm"
