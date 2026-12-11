"""One SQLite connection serves every worker thread, so statements must not interleave."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.features.memory import db


@pytest.fixture(params=["file", "memory"])
def shared_db(request, tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "race.db") if request.param == "file" else ":memory:")
    db.reset()
    c = db.conn()
    c.execute("CREATE TABLE race(owner TEXT, n INTEGER)")
    c.executemany("INSERT INTO race VALUES(?,?)", [(f"u{i % 5}", i) for i in range(200)])
    c.commit()
    yield
    db.reset()


def _read(i: int) -> str:
    owner = f"u{i % 5}"
    try:
        query = "SELECT * FROM race WHERE owner=? ORDER BY n"
        rows = db.conn().execute(query, (owner,)).fetchall()
        first = db.conn().execute(query, (owner,)).fetchone()
    except Exception as exc:  # noqa: BLE001 - every failure kind is the finding
        return type(exc).__name__
    if first["owner"] != owner or any(r["owner"] != owner for r in rows):
        return "another owner's row"
    return "ok" if len(rows) == 40 else "wrong row count"


def test_parallel_reads_return_only_the_callers_rows(shared_db):
    with ThreadPoolExecutor(16) as pool:
        results = set(pool.map(_read, range(3000)))
    assert results == {"ok"}


def test_reads_stay_correct_while_other_threads_write(shared_db):
    def work(i: int) -> str:
        if i % 4:
            return _read(i)
        with db.LOCK:
            db.conn().execute("UPDATE race SET n=n WHERE owner=?", (f"u{i % 5}",))
            db.conn().commit()
        return "ok"

    with ThreadPoolExecutor(16) as pool:
        results = set(pool.map(work, range(2000)))
    assert results == {"ok"}


def test_cursor_keeps_what_callers_use(shared_db):
    inserted = db.conn().execute("INSERT INTO race VALUES(?,?)", ("u9", 1))
    assert inserted.rowcount == 1 and inserted.lastrowid == 201
    cursor = db.conn().execute("SELECT n FROM race WHERE owner=? ORDER BY n", ("u0",))
    assert cursor.fetchone()["n"] == 0
    assert [r["n"] for r in cursor][:2] == [5, 10]
    assert cursor.fetchone() is None and cursor.fetchall() == []
