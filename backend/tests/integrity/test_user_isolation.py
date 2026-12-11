"""Cross-feature user isolation on a temporary synthetic application database."""

import re

from fastapi.testclient import TestClient

from app import services
from app.features.memory import db
from app.main import create_app


def _h(user):
    return {"X-Dev-User": user}


def test_profile_preference_timetable_notification_chat_are_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_AUTH_MODE", "dev-header")
    monkeypatch.setenv("CP_DB", str(tmp_path / "isolation.sqlite"))
    services.reset_cache()
    db.reset()
    with TestClient(create_app()) as client:
        body = {
            "department": "소프트웨어학과",
            "admissionYear": 2024,
            "residence": "commute",
            "commuteMinutes": 30,
            "interests": ["ai_data"],
            "hobbies": [],
            "goals": [],
        }
        assert client.post("/api/v1/onboarding/complete", headers=_h("a"), json=body).status_code == 200
        assert (
            client.post(
                "/api/v1/onboarding/complete", headers=_h("b"), json=body | {"interests": ["career"]}
            ).status_code
            == 200
        )
        assert client.get("/api/v1/profile", headers=_h("b")).json()["interests"] == ["career"]
        acts = client.get("/api/v1/activities/recommendations", headers=_h("a")).json()["activities"]
        assert (
            client.post(
                f"/api/v1/activities/{acts[0]['activityId']}/feedback", headers=_h("a"), json={"type": "save"}
            ).status_code
            == 201
        )
        assert client.get("/api/v1/activities/history", headers=_h("b")).json()["saved"] == []
        generated = client.post(
            "/api/v1/timetables/generate",
            headers=_h("a"),
            json={"semester": "2027-1", "request": "", "residence": "commute"},
        ).json()
        tid = generated["plans"][0]["timetableId"]
        assert client.post(f"/api/v1/timetables/{tid}/save", headers=_h("a"), json={}).status_code == 200
        assert client.get("/api/v1/timetables/saved", headers=_h("b")).json()["timetables"] == []
        assert (
            client.put("/api/v1/notifications/settings", headers=_h("a"), json={"notifyOffsets": ["D-7"]}).status_code
            == 200
        )
        assert client.get("/api/v1/notifications", headers=_h("b")).json()["notifyOffsets"] == ["D-3", "D-1"]
        with client.stream(
            "POST", "/api/v1/chat/messages", headers=_h("a"), json={"sessionId": "s", "question": "장학금 신청은?"}
        ) as response:
            body_text = "".join(response.iter_text())
        chat_id = int(re.search(r'"chatId":(\d+)', body_text).group(1))
        assert (
            client.put(f"/api/v1/chat/messages/{chat_id}/rating", headers=_h("b"), json={"rating": "up"}).status_code
            == 404
        )
    services.reset_cache()
    db.reset()
