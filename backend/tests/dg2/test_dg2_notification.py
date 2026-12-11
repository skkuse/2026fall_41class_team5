"""DG-2 MOCK notifications + push (SDD 6.14, FR-NOT-01..05)."""

API = "/api/v1"
KEYS = {"p256dh": "BMOCKKEY", "auth": "mockauth"}


def _sub(client, n=1, user="demo-user"):
    return client.post(
        f"{API}/push/subscriptions",
        json={"endpoint": f"https://push.example.test/{n}", "keys": KEYS},
        headers={"X-Dev-User": user},
    )


def test_empty_until_something_is_pinned(client):
    r = client.get(f"{API}/notifications")
    assert r.status_code == 200
    assert r.json() == {"notifications": [], "unreadCount": 0, "notifyOffsets": ["D-3", "D-1"], "mock": True}


def test_pinned_deadline_generates_d3_notification_once(client):
    client.put(f"{API}/briefings/5501/pin", json={"pinned": True})  # fake deadline = today+3
    first = client.get(f"{API}/notifications").json()
    assert [n["offset"] for n in first["notifications"]] == ["D-3"]
    n = first["notifications"][0]
    assert n["targetType"] == "notice" and n["targetId"] == 5501 and n["readAt"] is None
    assert first["unreadCount"] == 1
    again = client.get(f"{API}/notifications").json()
    assert [x["notificationId"] for x in again["notifications"]] == [n["notificationId"]]  # FR-NOT-03 no duplicates


def test_unpinned_or_no_deadline_makes_nothing(client):
    client.put(f"{API}/briefings/5502/pin", json={"pinned": True})  # D-7 not in default offsets yet
    assert client.get(f"{API}/notifications").json()["notifications"] == []


def test_mark_read_and_404(client):
    client.put(f"{API}/briefings/5501/pin", json={"pinned": True})
    nid = client.get(f"{API}/notifications").json()["notifications"][0]["notificationId"]
    assert client.put(f"{API}/notifications/{nid}/read").status_code == 204
    after = client.get(f"{API}/notifications").json()
    assert after["unreadCount"] == 0 and after["notifications"][0]["readAt"]
    r = client.put(f"{API}/notifications/999999/read")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_settings_change_offsets(client):
    client.put(f"{API}/briefings/5502/pin", json={"pinned": True})  # deadline today+7
    r = client.put(f"{API}/notifications/settings", json={"notifyOffsets": ["D-7", "D-1"]})
    assert r.status_code == 200 and r.json() == {"notifyOffsets": ["D-7", "D-1"]}
    got = client.get(f"{API}/notifications").json()
    assert [n["offset"] for n in got["notifications"]] == ["D-7"]


def test_settings_validation(client):
    assert client.put(f"{API}/notifications/settings", json={"notifyOffsets": ["D-9"]}).status_code == 400
    assert client.put(f"{API}/notifications/settings", json={"notifyOffsets": []}).status_code == 400


def test_notifications_are_per_user(client):
    client.put(f"{API}/briefings/5501/pin", json={"pinned": True})
    other = client.get(f"{API}/notifications", headers={"X-Dev-User": "demo-other"}).json()
    assert other["notifications"] == []


def test_vapid_key_is_a_labelled_mock(client):
    r = client.get(f"{API}/push/vapid-public-key")
    assert r.status_code == 200 and r.json()["mock"] is True and "MOCK" in r.json()["publicKey"]


def test_subscribe_update_unsubscribe(client):
    first = _sub(client)
    assert first.status_code == 201 and first.json()["subscriptionId"] >= 1
    dup = _sub(client)
    assert dup.status_code == 200 and dup.json() == first.json()
    r = client.request("DELETE", f"{API}/push/subscriptions", json={"endpoint": "https://push.example.test/1"})
    assert r.status_code == 204


def test_invalid_subscription_and_max_three(client):
    bad = client.post(f"{API}/push/subscriptions", json={"endpoint": "ftp://x", "keys": KEYS})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "INVALID_SUBSCRIPTION"
    for i in range(4):
        _sub(client, i)
    from app import services

    assert len(services.get("notification")._subs["demo-user"]) == 3
