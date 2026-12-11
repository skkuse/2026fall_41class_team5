"""공강 meetups: concurrent last-seat requests, cancelled meetups, permissions, calendar without duplicates, and
free-time matching from the requester's own classes only (nobody's timetable is exposed)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.campus_life import freetime
from app.campus_life.provider import KST
from app.campus_life.social import SocialService, social_service
from app.main import create_app

URL = "/api/v1/social"
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=KST)  # Friday
H = lambda u: {"X-Dev-User": u}  # noqa: E731
CLASSES = {  # synthetic drafts
    "guest": [
        {"code": "SWE3002", "name": "소프트웨어공학개론", "times": [{"day": "금", "start": "12:00", "end": "14:45"}]}
    ],
    "owner": [{"code": "SWE9999", "name": "비공개과목", "times": [{"day": "금", "start": "09:00", "end": "18:00"}]}],
}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "gongang.db"))
    monkeypatch.setattr(SocialService, "_now", staticmethod(lambda: NOW))
    monkeypatch.setattr(freetime, "_draft", lambda user: CLASSES.get(user, []))
    c = TestClient(create_app())
    for u in ("owner", "guest", *(f"u{i}" for i in range(6))):
        assert c.put(f"{URL}/profile", json={"nickname": f"합성 {u}"}, headers=H(u)).status_code == 200
    return c


def create(c, time="17:00", capacity=3, **extra):
    body = {"title": "소공개 시험 스터디", "date": "2026-12-11", "time": time, "campus": "자연과학", "capacity": capacity,
            "kind": "study", "durationMinutes": 60, **extra}  # fmt: skip
    r = c.post(f"{URL}/meetups", json=body, headers=H("owner"))
    assert r.status_code == 201, r.text
    return r.json()["meetupId"]


def test_concurrent_last_seat_requests_admit_exactly_one(client):
    mid = create(client, capacity=1)
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda i: client.post(f"{URL}/meetups/{mid}/applications", headers=H(f"u{i}")).status_code, range(6)))  # fmt: skip
    assert codes.count(201) == 1 and codes.count(409) == 5


def test_accept_respects_capacity_and_cancelled_meetups_refuse(client):
    mid = create(client, capacity=1)
    app = client.post(f"{URL}/meetups/{mid}/applications", headers=H("guest")).json()
    assert client.patch(f"{URL}/meetups/{mid}/applications/{app['applicationId']}", json={"status": "accepted"},
                        headers=H("guest")).status_code == 403  # fmt: skip
    ok = client.patch(f"{URL}/meetups/{mid}/applications/{app['applicationId']}", json={"status": "accepted"},
                      headers=H("owner"))  # fmt: skip
    assert ok.status_code == 200 and social_service.meetup(mid)["acceptedCount"] == 1
    mid2 = create(client)
    assert client.post(f"{URL}/meetups/{mid2}/cancel", headers=H("guest")).status_code == 403
    assert client.post(f"{URL}/meetups/{mid2}/cancel", headers=H("owner")).json()["status"] == "cancelled"
    r = client.post(f"{URL}/meetups/{mid2}/applications", headers=H("u1"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANCELLED"


def test_calendar_only_for_members_and_never_twice(client):
    mid = create(client)
    app = client.post(f"{URL}/meetups/{mid}/applications", headers=H("guest")).json()
    assert client.post(f"{URL}/meetups/{mid}/calendar", headers=H("guest")).status_code == 403  # still pending
    client.patch(f"{URL}/meetups/{mid}/applications/{app['applicationId']}", json={"status": "accepted"}, headers=H("owner"))  # fmt: skip
    for _ in range(2):
        assert client.post(f"{URL}/meetups/{mid}/calendar", headers=H("guest")).json()["inCalendar"] is True
    assert len(social_service.calendar_events("guest")) == 1
    assert social_service.calendar_events("u1") == []
    from app.campus_life.service import CampusLifeService

    shown = [e for e in CampusLifeService()._all("guest") if e.event_id.startswith("meetup-cal:")]
    assert [e.title for e in shown] == ["[모임] 소공개 시험 스터디"]  # in my schedule exactly once
    assert client.post(f"{URL}/meetups/{mid}/cancel", headers=H("owner")).status_code == 200
    assert social_service.calendar_events("guest") == []


def test_free_time_match_uses_only_my_classes(client):
    during, after = create(client, time="12:30"), create(client, time="17:00", courseCode="SWE3002")
    body = client.get(f"{URL}/lounge", headers=H("guest")).json()
    items = {m["meetupId"]: m for m in body["meetups"]}
    assert items[during]["fitsMyFreeTime"] is False and items[after]["fitsMyFreeTime"] is True
    assert items[after]["sameClass"] is True and items[during]["sameClass"] is False
    text = str(body)
    assert "비공개과목" not in text and "SWE9999" not in text and "14:45" not in text  # nobody's timetable leaks
    nobody = {m["meetupId"]: m for m in client.get(f"{URL}/lounge", headers=H("u2")).json()["meetups"]}
    assert nobody[after]["fitsMyFreeTime"] is False  # no timetable -> no claim


def test_owner_sees_applicant_nicknames_only(client):
    mid = create(client)
    client.post(f"{URL}/meetups/{mid}/applications", headers=H("guest"))
    mine = client.get(f"{URL}/meetups/mine", headers=H("owner")).json()["meetups"]
    [apps] = [m["applications"] for m in mine if m["meetupId"] == mid]
    assert apps == [{"applicationId": apps[0]["applicationId"], "nickname": "합성 guest", "status": "pending"}]
    assert client.get(f"{URL}/meetups/mine", headers=H("guest")).json()["meetups"] == []


def test_gaps():
    assert freetime.gaps([(600, 660, "a"), (670, 720, "b")]) == [(540, 600), (720, 1260)]
