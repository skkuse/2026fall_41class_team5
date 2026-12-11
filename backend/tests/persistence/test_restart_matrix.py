"""Restart and owner-isolation matrix for every user-facing state family.

Each row is written by ``matrix-a``, all service caches are dropped, and a new
FastAPI app reads the same SQLite file.  The assertions intentionally inspect
the owner-specific value, rather than only checking that a response is 200.
"""

import re

from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.main import create_app


def _h(user: str) -> dict[str, str]:
    return {"X-Dev-User": user}


def _onboard(client: TestClient, user: str) -> None:
    response = client.post(
        "/api/v1/onboarding/complete",
        headers=_h(user),
        json={
            "department": "소프트웨어학과",
            "admissionYear": 2024,
            "residence": "commute",
            "commuteMinutes": 35,
            "interests": ["ai_data"],
            "hobbies": [],
            "goals": [],
        },
    )
    assert response.status_code == 200, response.text


def test_restart_matrix_is_durable_and_user_scoped(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_AUTH_MODE", "dev-header")
    db_path = str(tmp_path / "matrix.sqlite")
    monkeypatch.setenv("CP_DB", db_path)
    services.reset_cache()
    db.reset()
    state.reset()

    with TestClient(create_app()) as client:
        _onboard(client, "matrix-a")
        _onboard(client, "matrix-b")

        # onboarding draft, profile, completed courses
        draft = {"step": 3, "answers": {"interests": ["ai_data"]}}
        assert client.put("/api/v1/onboarding/draft", headers=_h("matrix-a"), json=draft).status_code == 200
        course = {
            "courseCode": "SWE1001",
            "courseName": "Demo Course",
            "credits": 3,
            "category": "전공기초",
            "area": "소프트웨어",
            "semester": "2026-1",
            "source": "text",
        }
        assert (
            client.put("/api/v1/completed-courses", headers=_h("matrix-a"), json={"courses": [course]}).status_code
            == 200
        )

        # guide checklist
        item = client.get("/api/v1/guide/checklist", headers=_h("matrix-a")).json()["items"][0]
        assert (
            client.put(
                f"/api/v1/guide/checklist/{item['itemId']}",
                headers=_h("matrix-a"),
                json={"done": True, "changedAt": "2026-12-02T10:00:00+09:00"},
            ).status_code
            == 200
        )

        # chat log + rating + durable chat-to-briefing pin
        with client.stream(
            "POST",
            "/api/v1/chat/messages",
            headers=_h("matrix-a"),
            json={"sessionId": "matrix", "question": "장학금 신청은 언제인가요?"},
        ) as response:
            body = "".join(response.iter_text())
        assert response.status_code == 200
        chat_id = int(re.search(r'"chatId":(\d+)', body).group(1))
        assert (
            client.put(
                f"/api/v1/chat/messages/{chat_id}/rating", headers=_h("matrix-a"), json={"rating": "down"}
            ).status_code
            == 200
        )
        assert client.post(f"/api/v1/chat/messages/{chat_id}/pin", headers=_h("matrix-a")).status_code == 201

        # briefing pin/view, saved activity, notification settings/read
        assert (
            client.put("/api/v1/briefings/5501/pin", headers=_h("matrix-a"), json={"pinned": True}).status_code == 200
        )
        assert client.post("/api/v1/briefings/5501/view", headers=_h("matrix-a")).status_code == 204
        activities = client.get("/api/v1/activities/recommendations", headers=_h("matrix-a")).json()["activities"]
        assert activities
        activity_id = activities[0]["activityId"]
        assert (
            client.post(
                f"/api/v1/activities/{activity_id}/feedback", headers=_h("matrix-a"), json={"type": "save"}
            ).status_code
            == 201
        )
        assert (
            client.put(
                "/api/v1/notifications/settings", headers=_h("matrix-a"), json={"notifyOffsets": ["D-7"]}
            ).status_code
            == 200
        )
        notifications = client.get("/api/v1/notifications", headers=_h("matrix-a")).json()["notifications"]
        assert notifications
        notification_id = notifications[0]["notificationId"]
        assert client.put(f"/api/v1/notifications/{notification_id}/read", headers=_h("matrix-a")).status_code == 204

        # saved timetable
        generated = client.post(
            "/api/v1/timetables/generate",
            headers=_h("matrix-a"),
            json={"semester": "2027-1", "request": "월요일 공강", "residence": "commute"},
        )
        assert generated.status_code == 200 and generated.json()["plans"]
        timetable_id = generated.json()["plans"][0]["timetableId"]
        assert (
            client.post(f"/api/v1/timetables/{timetable_id}/save", headers=_h("matrix-a"), json={}).status_code == 200
        )

    # Simulate a process restart: every feature must reopen the same CP_DB.
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as restarted:
        assert restarted.get("/api/v1/onboarding/draft", headers=_h("matrix-a")).json()["step"] == 3
        assert restarted.get("/api/v1/onboarding/draft", headers=_h("matrix-b")).json()["step"] == 1
        assert restarted.get("/api/v1/completed-courses", headers=_h("matrix-a")).json()["courses"]
        assert not restarted.get("/api/v1/completed-courses", headers=_h("matrix-b")).json()["courses"]
        assert any(i["done"] for i in restarted.get("/api/v1/guide/checklist", headers=_h("matrix-a")).json()["items"])
        assert not any(
            i["done"] for i in restarted.get("/api/v1/guide/checklist", headers=_h("matrix-b")).json()["items"]
        )
        assert (
            restarted.put(
                f"/api/v1/chat/messages/{chat_id}/rating", headers=_h("matrix-b"), json={"rating": "up"}
            ).status_code
            == 404
        )
        assert restarted.post(f"/api/v1/chat/messages/{chat_id}/pin", headers=_h("matrix-b")).status_code == 404
        assert any(
            i["isPinned"] for i in restarted.get("/api/v1/briefings/today", headers=_h("matrix-a")).json()["briefings"]
        )
        assert not any(
            i["isPinned"] for i in restarted.get("/api/v1/briefings/today", headers=_h("matrix-b")).json()["briefings"]
        )
        assert restarted.get("/api/v1/activities/history", headers=_h("matrix-a")).json()["saved"]
        assert not restarted.get("/api/v1/activities/history", headers=_h("matrix-b")).json()["saved"]
        assert restarted.get("/api/v1/timetables/saved", headers=_h("matrix-a")).json()["timetables"]
        assert not restarted.get("/api/v1/timetables/saved", headers=_h("matrix-b")).json()["timetables"]
        a_notifications = restarted.get("/api/v1/notifications", headers=_h("matrix-a")).json()
        assert a_notifications["notifyOffsets"] == ["D-7"]
        assert any(i["readAt"] for i in a_notifications["notifications"])
        assert restarted.get("/api/v1/notifications", headers=_h("matrix-b")).json()["notifyOffsets"] == ["D-3", "D-1"]
