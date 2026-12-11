"""Real-mode multi-user and IDOR audit evidence.

The strict xfail documents a known restart defect; it is intentionally not
turned into a passing assertion until timetable persistence is implemented.
"""

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "audit.sqlite"))
    services.reset_cache()
    db.reset()
    with TestClient(create_app()) as test_client:
        yield test_client
    services.reset_cache()
    db.reset()


def h(user: str) -> dict[str, str]:
    return {"X-Dev-User": user}


def onboard(client: TestClient, user: str, interest: str, residence: str) -> None:
    response = client.post(
        "/api/v1/onboarding/complete",
        headers=h(user),
        json={
            "department": "소프트웨어학과",
            "admissionYear": 2024,
            "residence": residence,
            "commuteMinutes": 35 if residence == "commute" else None,
            "interests": [interest],
            "hobbies": [],
            "goals": [],
        },
    )
    assert response.status_code == 200, response.text


def test_users_have_independent_profile_activity_checklist_and_chat(client):
    onboard(client, "audit-a", "ai_data", "commute")
    onboard(client, "audit-b", "exchange", "dorm")
    onboard(client, "audit-c", "arts_culture", "commute")

    assert client.get("/api/v1/profile", headers=h("audit-a")).json()["residence"] == "commute"
    assert client.get("/api/v1/profile", headers=h("audit-b")).json()["residence"] == "dorm"
    client.put("/api/v1/activities/club-divisions", headers=h("audit-a"), json={"divisions": ["science_tech"]})
    a = client.get("/api/v1/activities/recommendations", headers=h("audit-a")).json()
    b = client.get("/api/v1/activities/recommendations", headers=h("audit-b")).json()
    assert a["activities"] and b["activities"]
    assert a["activities"][0]["reason"] != b["activities"][0]["reason"]

    item = client.get("/api/v1/guide/checklist", headers=h("audit-a")).json()["items"][0]
    changed = client.put(
        f"/api/v1/guide/checklist/{item['itemId']}",
        headers=h("audit-a"),
        json={"done": True, "changedAt": "2026-12-02T10:00:00+09:00"},
    )
    assert changed.status_code == 200 and changed.json()["done"] is True
    b_checklist = client.get("/api/v1/guide/checklist", headers=h("audit-b")).json()["items"]
    assert not any(row["itemId"] == item["itemId"] and row["done"] for row in b_checklist)

    with client.stream(
        "POST",
        "/api/v1/chat/messages",
        headers=h("audit-a"),
        json={"sessionId": "audit", "question": "장학금 신청은 언제인가요?"},
    ) as response:
        body = "".join(response.iter_text())
    assert response.status_code == 200 and '"status":"answered"' in body


def test_chat_and_timetable_ids_are_user_scoped(client):
    onboard(client, "audit-a", "ai_data", "commute")
    onboard(client, "audit-b", "exchange", "dorm")
    with client.stream(
        "POST",
        "/api/v1/chat/messages",
        headers=h("audit-a"),
        json={"sessionId": "audit", "question": "장학금 신청은 언제인가요?"},
    ) as response:
        body = "".join(response.iter_text())
    assert '"chatId":1' in body
    assert client.put("/api/v1/chat/messages/1/rating", headers=h("audit-b"), json={"rating": "up"}).status_code == 404
    assert client.post("/api/v1/chat/messages/1/pin", headers=h("audit-b")).status_code == 404

    request = {"semester": "2027-1", "request": "월요일 공강", "residence": "commute"}
    generated = client.post("/api/v1/timetables/generate", headers=h("audit-a"), json=request)
    assert generated.status_code == 200 and generated.json()["plans"]
    timetable_id = generated.json()["plans"][0]["timetableId"]
    assert client.post(f"/api/v1/timetables/{timetable_id}/save", headers=h("audit-b"), json={}).status_code == 404


def test_timetable_save_survives_new_app_instance(client, tmp_path):
    onboard(client, "audit-a", "ai_data", "commute")
    request = {"semester": "2027-1", "request": "월요일 공강", "residence": "commute"}
    generated = client.post("/api/v1/timetables/generate", headers=h("audit-a"), json=request)
    assert generated.status_code == 200
    timetable_id = generated.json()["plans"][0]["timetableId"]
    assert client.post(f"/api/v1/timetables/{timetable_id}/save", headers=h("audit-a"), json={}).status_code == 200
    services.reset_cache()
    db.reset()
    from app.fakes import state

    state.reset()
    with TestClient(create_app()) as restarted:
        assert restarted.get("/api/v1/timetables/saved", headers=h("audit-a")).json()["timetables"]


def test_notification_state_survives_restart_and_is_user_scoped(client):
    client.put("/api/v1/briefings/5501/pin", headers=h("notify-a"), json={"pinned": True})
    before = client.get("/api/v1/notifications", headers=h("notify-a"))
    assert before.status_code == 200
    notification_id = before.json()["notifications"][0]["notificationId"]
    assert client.put(f"/api/v1/notifications/{notification_id}/read", headers=h("notify-a")).status_code == 204
    assert (
        client.put(
            "/api/v1/notifications/settings", headers=h("notify-a"), json={"notifyOffsets": ["D-3", "D-1"]}
        ).status_code
        == 200
    )
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as restarted:
        persisted = restarted.get("/api/v1/notifications", headers=h("notify-a")).json()
        assert persisted["notifyOffsets"] == ["D-3", "D-1"]
        assert persisted["notifications"][0]["readAt"]
        assert restarted.get("/api/v1/notifications", headers=h("notify-b")).json()["notifyOffsets"] == ["D-3", "D-1"]


def test_notification_read_marker_cannot_cross_users(client):
    client.put("/api/v1/briefings/5501/pin", headers=h("notify-a"), json={"pinned": True})
    item = client.get("/api/v1/notifications", headers=h("notify-a")).json()["notifications"][0]
    assert client.put(f"/api/v1/notifications/{item['notificationId']}/read", headers=h("notify-b")).status_code == 404
