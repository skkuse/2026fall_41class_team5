"""Issue #6: the lounge shows my application, and a meetup that has started cannot be joined."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.campus_life.provider import KST
from app.campus_life.social import SocialService
from app.main import create_app

URL = "/api/v1/social"
OWNER = {"X-Dev-User": "owner"}
GUEST = {"X-Dev-User": "guest"}
# Fixed clock: Friday 2026-12-11 18:39 KST (the demo day, after lunch).
NOW = datetime(2026, 12, 11, 18, 39, tzinfo=KST)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "meetups.db"))
    monkeypatch.setattr(SocialService, "_now", staticmethod(lambda: NOW))
    client = TestClient(create_app())
    for headers in (OWNER, GUEST):
        assert client.put(f"{URL}/profile", json={"nickname": "합성 사용자"}, headers=headers).status_code == 200
    return client


def create(client, title, date, time="12:00"):
    body = {"title": title, "date": date, "time": time, "campus": "인문사회", "capacity": 3}
    response = client.post(f"{URL}/meetups", json=body, headers=OWNER)
    assert response.status_code == 201, response.text
    return response.json()["meetupId"]


def apply(client, meetup_id, headers=GUEST):
    return client.post(f"{URL}/meetups/{meetup_id}/applications", headers=headers)


def lounge(client, headers=GUEST):
    return {m["meetupId"]: m for m in client.get(f"{URL}/lounge", headers=headers).json()["meetups"]}


def test_application_is_shown_right_away_and_after_reload(client):
    meetup_id = create(client, "저녁 밥약", "2026-12-11", "19:30")
    assert lounge(client)[meetup_id]["myApplication"] is None

    applied = apply(client, meetup_id).json()
    mine = {"applicationId": applied["applicationId"], "status": "pending"}
    assert lounge(client)[meetup_id]["myApplication"] == mine
    # A new client is what the browser sees after a reload.
    assert lounge(TestClient(create_app()))[meetup_id]["myApplication"] == mine
    # Only my own application is shown.
    assert lounge(client, OWNER)[meetup_id]["myApplication"] is None


def test_owner_decision_and_cancel_are_reflected(client):
    meetup_id = create(client, "스터디", "2026-12-12")
    application_id = apply(client, meetup_id).json()["applicationId"]
    decided = client.patch(
        f"{URL}/meetups/{meetup_id}/applications/{application_id}", json={"status": "accepted"}, headers=OWNER
    )
    assert decided.status_code == 200
    assert lounge(client)[meetup_id]["myApplication"]["status"] == "accepted"

    assert client.delete(f"{URL}/meetups/{meetup_id}/applications/{application_id}", headers=GUEST).status_code == 204
    assert lounge(client)[meetup_id]["myApplication"] is None
    assert apply(client, meetup_id).status_code == 201


@pytest.mark.parametrize(
    ("date", "time", "past"),
    [
        ("2026-12-11", "12:00", True),  # earlier today: the bug in #6
        ("2026-12-11", "18:39", True),  # starting right now
        ("2026-12-11", "18:40", False),
        ("2026-12-12", "09:00", False),
    ],
)
def test_started_meetup_is_marked_and_rejected(client, date, time, past):
    meetup_id = create(client, "밥약", date, time)
    assert lounge(client)[meetup_id]["isPast"] is past
    response = apply(client, meetup_id)
    if past:
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "EXPIRED"
    else:
        assert response.status_code == 201


def test_earlier_days_leave_the_lounge(client):
    yesterday = create(client, "어제 밥약", "2026-12-10", "20:00")
    today = create(client, "오늘 점심", "2026-12-11", "12:00")
    listed = lounge(client)
    assert yesterday not in listed
    assert today in listed and listed[today]["isPast"] is True
