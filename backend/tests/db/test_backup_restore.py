"""NFR-REL-03: user data in CP_DB can be snapshotted and restored after loss (scripts/db_backup.py)."""

import importlib.util
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.main import create_app

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "db_backup.py"
spec = importlib.util.spec_from_file_location("db_backup", SCRIPT)
db_backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db_backup)

USER = {"X-Dev-User": "backup-a"}
COURSE = {
    "courseCode": "SWE1001",
    "courseName": "Demo Course",
    "credits": 3,
    "category": "전공기초",
    "area": "소프트웨어",
    "semester": "2026-1",
    "source": "text",
}


def restart() -> TestClient:
    """What a server restart does to the app: every cached store and connection is dropped."""
    services.reset_cache()
    db.reset()
    state.reset()
    return TestClient(create_app())


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "app.sqlite"))
    yield tmp_path / "app.sqlite"
    services.reset_cache()
    db.reset()
    state.reset()


def write_user_data(client: TestClient) -> str:
    onboarding = {
        "department": "소프트웨어학과",
        "admissionYear": 2024,
        "residence": "commute",
        "commuteMinutes": 35,
        "interests": ["ai_data"],
        "hobbies": [],
        "goals": [],
    }
    assert client.post("/api/v1/onboarding/complete", headers=USER, json=onboarding).status_code == 200
    assert client.put("/api/v1/completed-courses", headers=USER, json={"courses": [COURSE]}).status_code == 200
    item = client.get("/api/v1/guide/checklist", headers=USER).json()["items"][0]
    done = {"done": True, "changedAt": "2026-12-02T10:00:00+09:00"}
    assert client.put(f"/api/v1/guide/checklist/{item['itemId']}", headers=USER, json=done).status_code == 200
    return item["itemId"]


def read_user_data(client: TestClient, item_id: str) -> tuple:
    profile = client.get("/api/v1/profile", headers=USER).json()
    courses = client.get("/api/v1/completed-courses", headers=USER).json()["courses"]
    items = {i["itemId"]: i for i in client.get("/api/v1/guide/checklist", headers=USER).json()["items"]}
    return profile.get("department"), [c["courseCode"] for c in courses], items[item_id]["done"]


def test_data_lost_after_backup_comes_back_after_restore(app_db, tmp_path):
    item_id = write_user_data(restart())
    snapshot = db_backup.backup(app_db, tmp_path / "backups", keep=7)
    assert db_backup.verify(snapshot)  # integrity, checksum, counts

    # Lose everything: the file is gone and a fresh server starts with an empty database.
    services.reset_cache()
    db.reset()
    app_db.unlink()
    fresh = restart()
    assert fresh.get("/api/v1/completed-courses", headers=USER).json()["courses"] == []

    services.reset_cache()
    db.reset()
    db_backup.restore(snapshot, app_db, tmp_path / "backups")
    assert read_user_data(restart(), item_id) == ("소프트웨어학과", ["SWE1001"], True)


def test_restore_keeps_the_replaced_file_and_drops_its_wal(app_db, tmp_path):
    write_user_data(restart())
    snapshot = db_backup.backup(app_db, tmp_path / "backups", keep=7)
    services.reset_cache()
    db.reset()
    stale_wal = Path(str(app_db) + "-wal")
    stale_wal.write_bytes(b"left over from the old file")

    safety = db_backup.restore(snapshot, app_db, tmp_path / "backups")
    assert safety is not None and "-pre-restore-" in safety.name and safety.exists()
    assert not stale_wal.exists()


def make_db(path: Path, rows: int = 3) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t (v) VALUES (?)", [(f"row{n}",) for n in range(rows)])
    con.commit()
    con.close()
    return path


def test_changed_snapshot_is_refused_and_database_untouched(tmp_path):
    live = make_db(tmp_path / "live.sqlite", rows=5)
    snapshot = db_backup.backup(make_db(tmp_path / "other.sqlite", rows=1), tmp_path / "out", keep=0)
    with snapshot.open("r+b") as handle:  # flip bytes after the header: checksum no longer matches
        handle.seek(200)
        handle.write(b"\x00\x01\x02\x03")
    before = db_backup.sha256(live)
    with pytest.raises(db_backup.BackupError):
        db_backup.restore(snapshot, live, tmp_path / "out")
    assert db_backup.sha256(live) == before
    assert db_backup.table_counts(live) == {"t": 5}


def test_only_the_newest_snapshots_are_kept(tmp_path):
    live = make_db(tmp_path / "live.sqlite")
    made = [db_backup.backup(live, tmp_path / "out", keep=2) for _ in range(4)]
    kept = sorted(p.name for p in (tmp_path / "out").glob("*.sqlite"))
    assert kept == sorted(p.name for p in made[-2:])
    assert len(list((tmp_path / "out").glob("*.json"))) == 2


def test_cli_counts_only_and_restore_needs_yes(tmp_path, capsys):
    live = make_db(tmp_path / "live.sqlite")
    out = tmp_path / "out"
    assert db_backup.main(["x", "backup", "--db", str(live), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "1 tables, 3 rows" in printed and "row0" not in printed
    snapshot = next(out.glob("*.sqlite"))
    assert db_backup.main(["x", "restore", str(snapshot), "--db", str(live), "--out", str(out)]) == 2
    assert db_backup.main(["x", "restore", str(snapshot), "--db", str(live), "--out", str(out), "--yes"]) == 0
