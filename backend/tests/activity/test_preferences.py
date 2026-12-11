from datetime import date, timedelta

import pytest

from app.features.memory import db
from app.features.memory import preferences as pref

D0 = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def _db(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_DB", str(tmp_path / "t.db"))
    db.reset()
    yield
    db.reset()


def test_event_weights_follow_plan():
    pref.record_event("u", 1, "open", "sports", ["a"], D0)
    pref.record_event("u", 2, "pin", "sports", [], D0)
    pref.record_event("u", 3, "save", "sports", [], D0)
    w = pref.weights("u", D0)
    assert w["division:sports"] == pytest.approx(0.1 + 0.3 + 0.2)
    assert w["tag:a"] == pytest.approx(0.1)


def test_not_interested_division_and_tag_differ():
    pref.record_event("u", 1, "not_interested", "sports", ["x"], D0)
    w = pref.weights("u", D0)
    assert w["division:sports"] == pytest.approx(-0.5) and w["tag:x"] == pytest.approx(-0.2)


def test_idempotent_per_user_activity_type():
    assert pref.record_event("u", 1, "participate", "sports", ["a"], D0) is True
    assert pref.record_event("u", 1, "participate", "sports", ["a"], D0) is False
    assert pref.weights("u", D0)["division:sports"] == pytest.approx(0.5)
    assert pref.record_event("other", 1, "participate", "sports", [], D0) is True


def test_clamped_to_range():
    for i in range(5):
        pref.record_event("u", i, "participate", "sports", [], D0)
    assert pref.weights("u", D0)["division:sports"] == 1.0
    for i in range(10, 20):
        pref.record_event("v", i, "not_interested", "hobby", [], D0)
    assert pref.weights("v", D0)["division:hobby"] == -1.0


def test_daily_decay():
    pref.record_event("u", 1, "participate", "sports", [], D0)
    w = pref.weights("u", D0 + timedelta(days=2))["division:sports"]
    assert w == pytest.approx(0.5 * 0.95**2)


def test_unknown_event_rejected():
    with pytest.raises(ValueError):
        pref.record_event("u", 1, "bogus", None, [], D0)


def test_init_divisions_does_not_lower():
    pref.record_event("u", 1, "participate", "sports", [], D0)
    pref.record_event("u", 2, "participate", "sports", [], D0)
    pref.init_divisions("u", ["sports", "hobby"], D0)
    w = pref.weights("u", D0)
    assert w["division:sports"] == pytest.approx(1.0) and w["division:hobby"] == pytest.approx(0.6)
