"""FR-NOT-06 / NFR-PER-14: due notifications go to the push outbox, never between 22:00 and 08:00 KST."""

import json
from datetime import date, datetime, timedelta

import pytest

from app import services
from app.contracts import notification as N
from app.features.notification.dispatcher import KST, NotificationDispatcher, in_quiet_hours, quiet_hours_end
from app.features.notification.store import NotificationStore

API = "/api/v1"
KEYS = {"p256dh": "BMOCKKEY", "auth": "mockauth"}


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST)


def item(nid: int, due: datetime) -> N.NotificationItem:
    return N.NotificationItem(
        notificationId=nid,
        title=f"[D-1] 합성 공지 {nid}",
        body="마감까지 1일 남았어요.",
        targetType="notice",
        targetId=nid,
        offset="D-1",
        sentAt=due.isoformat(),
    )


@pytest.mark.parametrize(
    ("hour", "minute", "quiet"),
    [(21, 59, False), (22, 0, True), (23, 30, True), (0, 0, True), (7, 59, True), (8, 0, False), (12, 0, False)],
)
def test_quiet_hours_boundaries(hour, minute, quiet):
    assert in_quiet_hours(at(date(2026, 12, 10), hour, minute)) is quiet


def test_quiet_hours_end_is_the_next_8am():
    day = date(2026, 12, 10)
    assert quiet_hours_end(at(day, 23, 0)) == at(day + timedelta(days=1), 8)
    assert quiet_hours_end(at(day, 6, 30)) == at(day, 8)
    assert quiet_hours_end(at(day, 15, 0)) == at(day, 15)
    # Another offset still means Korean time: 14:00 UTC is 23:00 KST.
    assert in_quiet_hours(datetime.fromisoformat("2026-12-10T14:00:00+00:00"))


@pytest.fixture
def dispatcher(tmp_path):
    store = NotificationStore(str(tmp_path / "n.db"))
    store.add_subscription("alice", "https://push.example.test/a")
    return NotificationDispatcher(store, tmp_path / "outbox")


def outbox_files(dispatcher):
    return sorted(dispatcher.outbox.glob("*.json")) if dispatcher.outbox.exists() else []


def test_held_at_night_and_sent_once_at_8(dispatcher):
    day = date(2026, 12, 10)
    items = [item(1, at(day, 8)), item(2, at(day + timedelta(days=2), 8))]

    night = dispatcher.dispatch("alice", items, at(day, 23))
    assert (night.sent, night.deferred, night.not_due) == ([], [1], [2])
    assert night.resume_at == at(day + timedelta(days=1), 8).isoformat()
    assert outbox_files(dispatcher) == []

    morning = dispatcher.dispatch("alice", items, at(day + timedelta(days=1), 8))
    assert (morning.sent, morning.not_due) == ([1], [2])
    files = outbox_files(dispatcher)
    assert len(files) == 1
    payload = json.loads(files[0].read_text())
    assert payload["mock"] is True and payload["notificationId"] == 1 and payload["subscriptionIds"] == [1]
    assert "endpoint" not in json.dumps(payload)  # the push URL stays in the database

    again = dispatcher.dispatch("alice", items, at(day + timedelta(days=1), 9))
    assert (again.sent, again.already_sent) == ([], [1])
    assert len(outbox_files(dispatcher)) == 1


def test_sent_record_survives_a_new_store(dispatcher, tmp_path):
    day = date(2026, 12, 10)
    dispatcher.dispatch("alice", [item(1, at(day, 8))], at(day, 9))
    reopened = NotificationDispatcher(NotificationStore(str(tmp_path / "n.db")), dispatcher.outbox)
    assert reopened.dispatch("alice", [item(1, at(day, 8))], at(day, 10)).already_sent == [1]


def test_no_subscription_no_push(dispatcher):
    day = date(2026, 12, 10)
    result = dispatcher.dispatch("bob", [item(1, at(day, 8))], at(day, 9))
    assert result.counts() == {"sent": 0, "deferred": 0, "notDue": 0, "alreadySent": 0, "resumeAt": None}
    assert outbox_files(dispatcher) == []


def test_pinned_deadline_is_dispatched_through_the_service(client, monkeypatch, tmp_path):
    monkeypatch.setenv("CP_PUSH_OUTBOX_DIR", str(tmp_path / "push"))
    services.reset_cache()
    client.put(f"{API}/briefings/5501/pin", json={"pinned": True})  # fake deadline today+3 -> D-3 due today 08:00
    client.post(f"{API}/push/subscriptions", json={"endpoint": "https://push.example.test/1", "keys": KEYS})
    service = services.get("notification")
    today = datetime.now(KST).date()

    night = service.dispatch_all(at(today, 23))
    assert night["demo-user"].counts()["deferred"] == 1
    assert not (tmp_path / "push").exists()

    morning = service.dispatch_all(at(today + timedelta(days=1), 8))
    assert morning["demo-user"].counts()["sent"] == 1
    assert len(list((tmp_path / "push").glob("*.json"))) == 1
    # The in-app list is unchanged by dispatching.
    assert client.get(f"{API}/notifications").json()["unreadCount"] == 1
