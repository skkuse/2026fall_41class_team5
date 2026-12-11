"""A check-in is a self-set status with a place id, so the status rules decide who sees the place."""

from fastapi.testclient import TestClient

from app.features.memory import db
from app.main import create_app


def _api(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "checkin.sqlite"))
    return TestClient(create_app())


def _h(user):
    return {"X-Dev-User": user}


def _check_in(api, user, visibility):
    body = {"preset": "밥 먹는 중", "visibility": visibility, "campusId": "natural", "buildingId": "nsc-71"}
    return api.post("/api/v1/social/status", json=body, headers=_h(user))


def _place_seen_by(api, viewer, user):
    lounge = api.get("/api/v1/social/lounge", headers=_h(viewer)).json()
    status = next(p for p in lounge["profiles"] if p["userId"] == user)["status"]
    return status and status["buildingId"]


def test_check_in_survives_reconnect_and_ends_on_check_out(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    status = _check_in(api, "alice", "public").json()
    db.reset()  # a new connection, as after a restart
    assert api.get("/api/v1/social/profile", headers=_h("alice")).json()["status"]["buildingId"] == "nsc-71"
    assert api.delete(f"/api/v1/social/status/{status['statusId']}", headers=_h("alice")).status_code == 204
    assert api.get("/api/v1/social/profile", headers=_h("alice")).json()["status"] is None


def test_place_follows_status_visibility_and_moves(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    api.put("/api/v1/social/profile", json={"nickname": "A", "visibility": "public"}, headers=_h("alice"))
    for visibility, expected in (("public", "nsc-71"), ("friends", None), ("private", None)):
        assert _check_in(api, "alice", visibility).status_code == 201
        assert _place_seen_by(api, "mallory", "alice") == expected
        assert _place_seen_by(api, "alice", "alice") == "nsc-71"


def test_place_id_is_validated(monkeypatch, tmp_path):
    api = _api(monkeypatch, tmp_path)
    body = {"preset": "밥 먹는 중", "buildingId": "../etc"}
    assert api.post("/api/v1/social/status", json=body, headers=_h("alice")).status_code == 400
