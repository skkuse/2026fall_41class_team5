"""Synthetic-only transaction and concurrency checks for shared SQLite stores."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.features.memory import db, preferences
from app.features.timetable import store as timetable_store


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "integrity.sqlite"))
    db.reset()
    yield
    db.reset()


def test_timetable_overwrite_failure_rolls_back_delete(isolated_db):
    timetable_store.save(
        "u", {"timetableId": 1, "semester": "2027-1", "totalCredits": 3, "courseCodes": [], "createdAt": "now"}, False
    )
    conn = timetable_store._conn()
    conn.execute(
        "CREATE TRIGGER fail_timetable BEFORE INSERT ON saved_timetables BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
    )
    with pytest.raises(Exception, match="synthetic failure"):
        timetable_store.save(
            "u",
            {"timetableId": 2, "semester": "2027-1", "totalCredits": 3, "courseCodes": [], "createdAt": "now"},
            True,
        )
    conn.execute("DROP TRIGGER fail_timetable")
    assert [row["timetableId"] for row in timetable_store.saved_rows("u")] == [1]


def test_preference_event_failure_rolls_back_idempotency_marker(isolated_db):
    conn = db.conn()
    conn.execute(
        "CREATE TRIGGER fail_pref BEFORE INSERT ON pref_weights BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
    )
    with pytest.raises(Exception, match="synthetic failure"):
        preferences.record_event("u", 10, "save", "club", ["tag"])
    conn.execute("DROP TRIGGER fail_pref")
    assert conn.execute("SELECT COUNT(*) FROM pref_events WHERE user_id='u'").fetchone()[0] == 0


def test_parallel_timetable_saves_are_user_scoped_and_atomic(isolated_db):
    row = {"timetableId": 3, "semester": "2027-1", "totalCredits": 3, "courseCodes": [], "createdAt": "now"}

    def save(user):
        timetable_store.save(user, row, False)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(save, ["a"] * 8 + ["b"] * 8))
    assert len(timetable_store.saved_rows("a")) == 8
    assert len(timetable_store.saved_rows("b")) == 8


def test_preference_concurrent_edits_do_not_cross_users(isolated_db):
    def edit(user, activity):
        return preferences.record_event(user, activity, "save", "club", [f"tag-{activity}"])

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: edit("a", i), range(1, 9)))
        list(pool.map(lambda i: edit("b", i), range(9, 17)))
    assert conn_count("a") == conn_count("b") == 8
    assert set(preferences.weights("a")) != set(preferences.weights("b"))


def conn_count(user):
    return db.conn().execute("SELECT COUNT(*) FROM pref_events WHERE user_id=?", (user,)).fetchone()[0]
