"""Synthetic iCalendar files: time zones, re-import, changed events, per-user isolation."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.campus_life.provider import KST
from app.main import create_app

URL = "/api/v1/events/import/ics"


def calendar(*events: str) -> bytes:
    body = "".join(f"BEGIN:VEVENT\r\n{e.strip()}\r\nEND:VEVENT\r\n" for e in events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}END:VCALENDAR\r\n".replace("\n        ", "\r\n").encode()


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "ics.sqlite"))
    return TestClient(create_app())


def upload(client, raw: bytes, user="alice"):
    return client.post(URL, files={"file": ("s.ics", raw, "text/calendar")}, headers={"X-Dev-User": user})


def imported(client, user="alice") -> dict[str, dict]:
    events = client.get("/api/v1/events/today", headers={"X-Dev-User": user}).json()["events"]
    return {e["externalId"]: e for e in events if e["source"] == "user-imported ICS"}


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ("DTSTART:20261209T145900Z", "2026-12-09T23:59:00+09:00"),
        ("DTSTART:20261209T153000Z", "2026-12-10T00:30:00+09:00"),
        ("DTSTART:20261209T235900", "2026-12-09T23:59:00+09:00"),
        ("DTSTART;TZID=Asia/Seoul:20261209T235900", "2026-12-09T23:59:00+09:00"),
        ("DTSTART;TZID=America/New_York:20261209T100000", "2026-12-10T00:00:00+09:00"),
    ],
)
def test_time_zones_become_kst(client, start, expected):
    assert upload(client, calendar(f"UID:z\r\nSUMMARY:z\r\n{start}")).status_code == 200
    assert imported(client)["z"]["startAt"] == expected


def test_all_day_end_is_exclusive(client):
    one = "UID:one\r\nSUMMARY:a\r\nDTSTART;VALUE=DATE:20261210\r\nDTEND;VALUE=DATE:20261211"
    bare = "UID:bare\r\nSUMMARY:b\r\nDTSTART;VALUE=DATE:20261210"
    upload(client, calendar(one, bare))
    for uid in ("one", "bare"):
        assert imported(client)[uid]["dueAt"] == "2026-12-10T23:59:00+09:00"


def test_timed_event_without_end_is_due_at_its_start(client):
    upload(client, calendar("UID:d\r\nSUMMARY:d\r\nDTSTART:20261210T030000Z"))
    assert imported(client)["d"]["dueAt"] == "2026-12-10T12:00:00+09:00"


def test_alarm_does_not_overwrite_the_event(client):
    event = (
        "UID:a\r\nSUMMARY:Report\r\nDESCRIPTION:real text\r\nDTSTART:20261210T030000Z\r\n"
        "BEGIN:VALARM\r\nTRIGGER:-PT1H\r\nDESCRIPTION:Reminder\r\nSUMMARY:Alarm\r\nEND:VALARM"
    )
    upload(client, calendar(event))
    assert (imported(client)["a"]["title"], imported(client)["a"]["description"]) == ("Report", "real text")


def test_reimport_replaces_instead_of_duplicating(client):
    raw = calendar("UID:r\r\nSUMMARY:v1\r\nDTSTART:20261210T030000Z")
    for _ in range(3):
        assert upload(client, raw).json()["imported"] == 1
    assert len(imported(client)) == 1


def test_changed_and_cancelled_events_are_applied(client):
    first = calendar(
        "UID:moved\r\nSUMMARY:old\r\nDTSTART:20261210T030000Z",
        "UID:gone\r\nSUMMARY:gone\r\nDTSTART:20261211T030000Z",
        "UID:kept\r\nSUMMARY:kept\r\nDTSTART:20261212T030000Z",
    )
    upload(client, first)
    second = calendar(
        "UID:moved\r\nSUMMARY:new\r\nDTSTART:20261215T030000Z",
        "UID:gone\r\nSTATUS:CANCELLED\r\nDTSTART:20261211T030000Z",
    )
    result = upload(client, second).json()
    assert (result["imported"], result["removed"]) == (1, 1)
    now = imported(client)
    assert (now["moved"]["title"], now["moved"]["startAt"]) == ("new", "2026-12-15T12:00:00+09:00")
    assert "gone" not in now
    assert "kept" in now  # absent from a later file is not treated as deleted


def test_users_do_not_affect_each_other(client):
    upload(client, calendar("UID:same\r\nSUMMARY:A\r\nDTSTART:20261210T030000Z"), "alice")
    upload(client, calendar("UID:same\r\nSUMMARY:B\r\nDTSTART:20261211T030000Z"), "bob")
    assert imported(client, "alice")["same"]["title"] == "A"
    assert imported(client, "bob")["same"]["title"] == "B"
    assert imported(client, "alice")["same"]["eventId"] != imported(client, "bob")["same"]["eventId"]
    upload(client, calendar("UID:same\r\nSTATUS:CANCELLED\r\nDTSTART:20261211T030000Z"), "bob")
    assert imported(client, "bob") == {}
    client.delete(URL, headers={"X-Dev-User": "bob"})
    assert imported(client, "alice")["same"]["title"] == "A"
    assert imported(client, "carol") == {}


@pytest.mark.parametrize(
    "raw",
    [b"<html>login</html>", calendar("UID:x\r\nSUMMARY:x\r\nDTSTART:not-a-date")],
)
def test_unreadable_files_are_a_400_not_a_500(client, raw):
    result = upload(client, raw)
    assert result.status_code == 400, result.text
    assert result.json()["error"]["code"] == "ICS_INVALID"


def test_upcoming_import_reaches_unified_today_with_its_status(client):
    soon = (datetime.now(KST) + timedelta(days=1)).strftime("%Y%m%dT%H%M%S")
    upload(client, calendar(f"UID:soon\r\nSUMMARY:soon\r\nDTSTART;TZID=Asia/Seoul:{soon}"))
    event = imported(client)["soon"]
    assert (event["status"], event["provenance"], event["visibility"]) == ("upcoming", "user_imported", "private")


def test_date_valued_property_carrying_midnight_is_read_as_that_day(client):
    # Seen in a real LMS export: VALUE=DATE with a time part, DTSTART equal to DTEND.
    event = "UID:m\r\nSUMMARY:m\r\nDTSTART;VALUE=DATE:20261210T000000\r\nDTEND;VALUE=DATE:20261210T000000"
    result = upload(client, calendar(event))
    assert result.status_code == 200, result.text
    got = imported(client)["m"]
    assert (got["startAt"], got["dueAt"]) == ("2026-12-10T00:00:00+09:00", "2026-12-10T23:59:00+09:00")


@pytest.mark.parametrize(
    ("uid", "title", "expected"),
    [
        ("a", "알고리즘 3주차 과제", "assignment_due"),
        ("b", "실험 보고서 제출", "assignment_due"),
        ("event-assignment-7", "Week 3", "assignment_due"),
        ("c", "자료구조 중간고사", "exam"),
        ("d", "Quiz 2", "assignment_due"),
        ("g", "[퀴즈] 3주차", "assignment_due"),
        ("h", "Final Exam", "exam"),
        ("e", "동아리 모임", "personal"),
        ("f", "Examples session", "personal"),
    ],
)
def test_imported_events_are_classified(client, uid, title, expected):
    upload(client, calendar(f"UID:{uid}\r\nSUMMARY:{title}\r\nDTSTART:20261210T030000Z"))
    assert imported(client)[uid]["eventType"] == expected


def change(client, event_id, event_type, user="alice"):
    return client.put(f"{URL}/{event_id}/type", json={"eventType": event_type}, headers={"X-Dev-User": user})


def test_chosen_type_survives_reimport_and_is_per_user(client):
    raw = calendar("UID:t\r\nSUMMARY:과제\r\nDTSTART:20261210T030000Z")
    upload(client, raw)
    event_id = imported(client)["t"]["eventId"]
    assert change(client, event_id, "exam", user="mallory").status_code == 404
    assert change(client, event_id, "holiday").status_code == 400
    assert change(client, event_id, "personal").status_code == 200
    upload(client, raw)
    assert imported(client)["t"]["eventType"] == "personal"
    client.delete(URL, headers={"X-Dev-User": "alice"})
    upload(client, raw)
    assert imported(client)["t"]["eventType"] == "assignment_due"


def test_repeating_events_are_counted_but_time_zone_rules_are_not(client):
    zone = "BEGIN:VTIMEZONE\r\nBEGIN:STANDARD\r\nRRULE:FREQ=YEARLY\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"
    raw = calendar(
        "UID:w\r\nSUMMARY:w\r\nDTSTART:20261210T030000Z\r\nRRULE:FREQ=WEEKLY",
        "UID:o\r\nSUMMARY:o\r\nDTSTART:20261210T030000Z",
    ).replace(b"VERSION:2.0\r\n", b"VERSION:2.0\r\n" + zone.encode())
    assert upload(client, raw).json()["recurring"] == 1
