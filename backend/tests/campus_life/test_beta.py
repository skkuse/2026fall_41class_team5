from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import create_app

# Relative on purpose: a fixed date turns into an expired meetup once it passes.
NEXT_WEEK = (date.today() + timedelta(days=7)).isoformat()


def test_beta_router_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CP_BETA", raising=False)
    client = TestClient(create_app())
    assert client.get("/api/v1/events/today", headers={"X-Dev-User": "a"}).status_code == 404


def test_events_are_synthetic_deduped_and_user_isolated(monkeypatch):
    monkeypatch.setenv("CP_BETA", "1")
    client = TestClient(create_app())
    a = client.get("/api/v1/events/today", headers={"X-Dev-User": "alice"})
    b = client.get("/api/v1/events/today", headers={"X-Dev-User": "bob"})
    assert a.status_code == b.status_code == 200
    assert all(e["provenance"] == "synthetic" for e in a.json()["events"])
    assert len({e["eventId"] for e in a.json()["events"]}) == len(a.json()["events"])
    assert {e["userId"] for e in a.json()["events"]} == {"alice"}
    assert {e["userId"] for e in b.json()["events"]} == {"bob"}


def test_personal_events_are_crud_and_isolated(monkeypatch):
    monkeypatch.setenv("CP_BETA", "1")
    client = TestClient(create_app())
    headers = {"X-Dev-User": "alice"}
    payload = {"title": "스터디", "startAt": "2026-12-03T09:00:00+09:00", "dueAt": None}
    created = client.post("/api/v1/events/personal", json=payload, headers=headers)
    assert created.status_code == 201
    event_id = created.json()["eventId"]
    assert any(e["eventId"] == event_id for e in client.get("/api/v1/events/today", headers=headers).json()["events"])
    assert client.delete(f"/api/v1/events/personal/{event_id}", headers={"X-Dev-User": "bob"}).status_code == 404
    assert client.delete(f"/api/v1/events/personal/{event_id}", headers=headers).status_code == 204


def test_ics_import_is_kst_deduped_persistent_and_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "ics.sqlite"))
    client = TestClient(create_app())
    ics = b"""BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:study-1\r\nSUMMARY:Study\r\nDTSTART:20261204T010000Z\r\nDTEND:20261204T020000Z\r\nDESCRIPTION:Bring notes\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:study-1\r\nSUMMARY:Replacement\r\nDTSTART;TZID=Asia/Seoul:20261205T100000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"""
    result = client.post(
        "/api/v1/events/import/ics", files={"file": ("demo.ics", ics, "text/calendar")}, headers={"X-Dev-User": "alice"}
    )
    assert result.status_code == 200, result.text
    assert result.json()["imported"] == 1
    events = client.get("/api/v1/events/today", headers={"X-Dev-User": "alice"}).json()["events"]
    imported = [e for e in events if e["source"] == "user-imported ICS"]
    assert {e["externalId"] for e in imported} == {"study-1"}
    assert imported[0]["startAt"].endswith("+09:00")
    assert not any(
        e["source"] == "user-imported ICS"
        for e in client.get("/api/v1/events/today", headers={"X-Dev-User": "bob"}).json()["events"]
    )
    assert client.delete("/api/v1/events/import/ics", headers={"X-Dev-User": "alice"}).json()["deleted"] == 1


def test_ics_import_rejects_oversize_and_wrong_type(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "ics.sqlite"))
    client = TestClient(create_app())
    headers = {"X-Dev-User": "alice"}
    assert (
        client.post(
            "/api/v1/events/import/ics", files={"file": ("demo.txt", b"x", "text/plain")}, headers=headers
        ).status_code
        == 415
    )
    assert (
        client.post(
            "/api/v1/events/import/ics",
            files={"file": ("demo.ics", b"x" * 1_000_001, "text/calendar")},
            headers=headers,
        ).status_code
        == 413
    )


def test_social_meetup_application_rules_and_visibility(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "social.db"))
    client = TestClient(create_app())
    alice = {"X-Dev-User": "alice"}
    bob = {"X-Dev-User": "bob"}
    blocked = {"X-Dev-User": "blocked"}
    assert (
        client.put(
            "/api/v1/social/profile",
            json={"nickname": "앨리스", "interests": ["산책"], "visibility": "public"},
            headers=alice,
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/social/profile",
            json={"nickname": "밥", "interests": ["산책"], "visibility": "public"},
            headers=bob,
        ).status_code
        == 200
    )
    assert client.post("/api/v1/social/block/blocked", headers=alice).status_code == 204
    created = client.post(
        "/api/v1/social/meetups",
        json={
            "title": "점심 밥약",
            "date": NEXT_WEEK,
            "time": "12:00",
            "campus": "인문사회",
            "capacity": 1,
            "interestTags": ["산책"],
            "exchange": True,
        },
        headers=alice,
    )
    assert created.status_code == 201, created.text
    meetup_id = created.json()["meetupId"]
    assert client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=alice).status_code == 400
    first = client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=bob)
    assert first.status_code == 201
    assert client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=bob).status_code == 409
    assert client.post("/api/v1/social/block/alice", headers=blocked).status_code == 204
    assert all(
        profile["userId"] != "alice"
        for profile in client.get("/api/v1/social/lounge", headers=blocked).json()["profiles"]
    )
    assert (
        client.get("/api/v1/social/lounge?interest=산책", headers=alice).json()["meetups"][0]["meetupId"] == meetup_id
    )
    app_id = first.json()["applicationId"]
    assert (
        client.patch(
            f"/api/v1/social/meetups/{meetup_id}/applications/{app_id}", json={"status": "accepted"}, headers=bob
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/social/meetups/{meetup_id}/applications/{app_id}", json={"status": "accepted"}, headers=alice
        ).status_code
        == 200
    )
    assert (
        client.put("/api/v1/social/profile", json={"nickname": "카롤"}, headers={"X-Dev-User": "carol"}).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers={"X-Dev-User": "carol"}).status_code
        == 409
    )


def test_social_module_is_not_mounted_when_flag_is_unset(monkeypatch):
    monkeypatch.delenv("CP_BETA", raising=False)
    client = TestClient(create_app())
    assert client.get("/api/v1/social/lounge", headers={"X-Dev-User": "alice"}).status_code == 404


def test_social_application_returns_distinct_state_codes(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "social-states.db"))
    client = TestClient(create_app())
    owner = {"X-Dev-User": "owner"}
    applicant = {"X-Dev-User": "applicant"}
    unprofiled = {"X-Dev-User": "unprofiled"}
    blocked = {"X-Dev-User": "blocked"}
    profile = {"nickname": "합성 사용자", "visibility": "public", "exchangeOptIn": True}
    for headers in (owner, applicant, blocked):
        assert client.put("/api/v1/social/profile", json=profile, headers=headers).status_code == 200
    created = client.post(
        "/api/v1/social/meetups",
        json={
            "title": "상태 밥약",
            "date": NEXT_WEEK,
            "time": "12:00",
            "campus": "인문사회",
            "capacity": 1,
            "interestTags": [],
            "exchange": True,
        },
        headers=owner,
    )
    meetup_id = created.json()["meetupId"]
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=unprofiled).json()["error"]["code"]
        == "PROFILE_REQUIRED"
    )
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=owner).json()["error"]["code"]
        == "SELF_APPLICATION"
    )
    assert client.post("/api/v1/social/block/owner", headers=blocked).status_code == 204
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=blocked).json()["error"]["code"]
        == "FORBIDDEN"
    )
    first = client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=applicant)
    assert first.status_code == 201
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=applicant).json()["error"]["code"]
        == "DUPLICATE_APPLICATION"
    )
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers={"X-Dev-User": "other"}).json()[
            "error"
        ]["code"]
        == "PROFILE_REQUIRED"
    )
    assert client.post(f"/api/v1/social/meetups/{meetup_id}/close", headers=owner).status_code == 200
    assert (
        client.post(f"/api/v1/social/meetups/{meetup_id}/applications", headers=applicant).json()["error"]["code"]
        == "CLOSED"
    )


def test_social_application_rejects_past_meetup(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "social-expired.db"))
    client = TestClient(create_app())
    owner = {"X-Dev-User": "owner"}
    applicant = {"X-Dev-User": "applicant"}
    for headers in (owner, applicant):
        client.put("/api/v1/social/profile", json={"nickname": "합성 사용자"}, headers=headers)
    created = client.post(
        "/api/v1/social/meetups",
        json={"title": "지난 밥약", "date": "2020-01-01", "time": "12:00", "campus": "인문사회", "capacity": 2},
        headers=owner,
    )
    response = client.post(f"/api/v1/social/meetups/{created.json()['meetupId']}/applications", headers=applicant)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EXPIRED"
