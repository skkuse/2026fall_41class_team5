from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import create_app


def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "friends.sqlite"))
    return TestClient(create_app())


def h(user):
    return {"X-Dev-User": user}


def test_friend_request_lifecycle_and_idor(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    assert api.post("/api/v1/social/friends/requests", json={"targetId": "bob"}, headers=h("alice")).status_code == 201
    request = api.get("/api/v1/social/friends/requests", headers=h("bob")).json()["incoming"][0]
    assert (
        api.post(f"/api/v1/social/friends/requests/{request['requestId']}/accept", headers=h("mallory")).status_code
        == 403
    )
    assert (
        api.post(f"/api/v1/social/friends/requests/{request['requestId']}/accept", headers=h("bob")).status_code == 200
    )
    assert api.get("/api/v1/social/friends", headers=h("alice")).json()["friends"] == ["bob"]
    assert api.delete("/api/v1/social/friends/bob", headers=h("mallory")).status_code == 404
    assert api.delete("/api/v1/social/friends/bob", headers=h("alice")).status_code == 204


def test_friend_request_duplicate_crossed_self_and_cancel(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    assert api.post("/api/v1/social/friends/requests", json={"targetId": "bob"}, headers=h("alice")).status_code == 201
    assert api.post("/api/v1/social/friends/requests", json={"targetId": "bob"}, headers=h("alice")).status_code == 409
    assert api.post("/api/v1/social/friends/requests", json={"targetId": "alice"}, headers=h("bob")).status_code == 409
    assert (
        api.post("/api/v1/social/friends/requests", json={"targetId": "alice"}, headers=h("alice")).status_code == 400
    )
    req = api.get("/api/v1/social/friends/requests", headers=h("alice")).json()["outgoing"][0]
    assert api.post(f"/api/v1/social/friends/requests/{req['requestId']}/cancel", headers=h("alice")).status_code == 204


def test_status_visibility_expiry_and_block(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    api.post("/api/v1/social/friends/requests", json={"targetId": "bob"}, headers=h("alice"))
    req = api.get("/api/v1/social/friends/requests", headers=h("bob")).json()["incoming"][0]
    api.post(f"/api/v1/social/friends/requests/{req['requestId']}/accept", headers=h("bob"))
    created = api.post(
        "/api/v1/social/status",
        json={
            "preset": "공부하는 중",
            "visibility": "friends",
            "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        },
        headers=h("alice"),
    )
    assert created.status_code == 201
    status = api.get("/api/v1/social/users/alice/status", headers=h("bob"))
    assert status.status_code == 200 and status.json()["selfReported"] is True
    api.post("/api/v1/social/block/alice", headers=h("bob"))
    assert api.get("/api/v1/social/users/alice/status", headers=h("bob")).status_code == 403
    assert api.get("/api/v1/social/users/alice/status", headers=h("mallory")).status_code == 403


def test_status_selected_private_and_avatar_location_validation(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    profile = {
        "nickname": "앨리스",
        "campusId": "main",
        "buildingId": "library",
        "avatarAppearance": {
            "hairStyle": "short",
            "hairColor": "black",
            "skin": "light",
            "outfit": "hoodie",
            "glasses": True,
        },
    }
    assert (
        api.put("/api/v1/social/profile", json=profile, headers=h("alice")).json()["avatarAppearance"]["hairStyle"]
        == "short"
    )
    assert (
        api.post(
            "/api/v1/social/status", json={"customText": "x" * 141, "visibility": "private"}, headers=h("alice")
        ).status_code
        == 400
    )
    assert (
        api.post(
            "/api/v1/social/status", json={"customText": "비공개", "visibility": "private"}, headers=h("alice")
        ).status_code
        == 201
    )
    assert api.get("/api/v1/social/users/alice/status", headers=h("bob")).status_code == 403


def test_avatar_schema_and_public_status_are_exposed_without_cross_user_write(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    assert (
        api.put(
            "/api/v1/social/profile",
            json={"nickname": "합성 사용자", "visibility": "public", "avatarAppearance": {"hairStyle": "nope"}},
            headers=h("alice"),
        ).status_code
        == 400
    )
    assert (
        api.put(
            "/api/v1/social/profile",
            json={
                "nickname": "합성 사용자",
                "visibility": "public",
                "avatarAppearance": {
                    "hairStyle": "bob",
                    "hairColor": "brown",
                    "skinTone": "sand",
                    "outfit": "cardigan",
                    "bag": "tote",
                    "glasses": "round",
                },
            },
            headers=h("alice"),
        ).status_code
        == 200
    )
    created = api.post(
        "/api/v1/social/status",
        json={
            "preset": "같이 공부해요",
            "visibility": "public",
            "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        },
        headers=h("alice"),
    )
    assert created.status_code == 201
    profile = api.get("/api/v1/social/lounge", headers=h("bob")).json()["profiles"][0]
    assert profile["avatarAppearance"]["hairStyle"] == "bob"
    assert profile["status"]["preset"] == "같이 공부해요"
    assert api.put("/api/v1/social/profile", json={"nickname": "변조"}, headers=h("bob")).status_code == 200
    assert api.get("/api/v1/social/profile", headers=h("alice")).json()["nickname"] == "합성 사용자"


def test_own_profile_reports_active_status_until_cleared(monkeypatch, tmp_path):
    api = client(monkeypatch, tmp_path)
    headers = h("own-status")
    assert api.get("/api/v1/social/profile", headers=headers).json()["status"] is None
    created = api.post(
        "/api/v1/social/status", headers=headers, json={"preset": "집중하는 중", "visibility": "private"}
    ).json()
    assert api.get("/api/v1/social/profile", headers=headers).json()["status"]["statusId"] == created["statusId"]
    assert api.delete(f"/api/v1/social/status/{created['statusId']}", headers=headers).status_code == 204
    assert api.get("/api/v1/social/profile", headers=headers).json()["status"] is None
