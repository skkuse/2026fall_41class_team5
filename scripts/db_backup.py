#!/usr/bin/env python3
"""Back up and restore the app's SQLite database (NFR-REL-03). Standard library only, no network.

All user data the demo keeps (accounts, profile, completed courses, feedback, checklists, saved timetables,
notifications, beta plaza and calendar) lives in the one SQLite file named by CP_DB.

    # snapshot (safe while the server runs; uses SQLite's online backup)
    python3 scripts/db_backup.py backup  --db backend/beta.sqlite [--out backend/backups] [--keep 7]
    # check a snapshot: integrity, checksum, table row counts
    python3 scripts/db_backup.py verify  backend/backups/beta-20261211T080000.sqlite
    # restore (STOP THE SERVER FIRST); the current file is snapshotted before it is replaced
    python3 scripts/db_backup.py restore backend/backups/beta-20261211T080000.sqlite --db backend/beta.sqlite --yes

Output is counts and file names only. Snapshots contain personal data: they stay on this machine, under a
gitignored folder (backend/backups/), and are never committed or uploaded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "backend" / "backups"


class BackupError(Exception):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def table_counts(path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
        names = [
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {
            name: con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in names
        }


def integrity(path: Path) -> str:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
        return con.execute("PRAGMA integrity_check").fetchone()[0]


def _copy(source: Path, target: Path) -> None:
    """SQLite online backup: a consistent copy even while the server writes."""
    with (
        closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst)


def manifest_path(snapshot: Path) -> Path:
    return snapshot.with_suffix(".json")


def backup(db: Path, out: Path, keep: int, label: str | None = None) -> Path:
    if not db.is_file():
        raise BackupError(f"no database at {db}")
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(KST).strftime("%Y%m%dT%H%M%S")
    name = f"{db.stem}-{label}-{stamp}" if label else f"{db.stem}-{stamp}"
    snapshot = out / f"{name}.sqlite"
    n = 1
    while snapshot.exists():
        snapshot = out / f"{name}-{n}.sqlite"
        n += 1
    temporary = snapshot.with_suffix(".partial")
    _copy(db, temporary)
    if integrity(temporary) != "ok":
        temporary.unlink()
        raise BackupError("the copy failed SQLite integrity_check; nothing was kept")
    os.replace(temporary, snapshot)
    snapshot.chmod(0o600)
    manifest = {
        "source": db.name,
        "createdAt": datetime.now(KST).isoformat(timespec="seconds"),
        "sha256": sha256(snapshot),
        "tables": table_counts(snapshot),
    }
    manifest_path(snapshot).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1)
    )
    if keep > 0 and not label:
        _prune(out, db.stem, keep)
    return snapshot


def _prune(out: Path, stem: str, keep: int) -> None:
    """Keep the newest `keep` regular snapshots of this database; safety copies made by restore are kept."""
    regular = sorted(
        (p for p in out.glob(f"{stem}-*.sqlite") if "-pre-restore-" not in p.name),
        key=lambda p: p.stat().st_mtime,
    )
    for old in regular[:-keep]:
        old.unlink()
        manifest_path(old).unlink(missing_ok=True)


def verify(snapshot: Path) -> dict:
    if not snapshot.is_file():
        raise BackupError(f"no snapshot at {snapshot}")
    if integrity(snapshot) != "ok":
        raise BackupError("snapshot failed SQLite integrity_check")
    manifest = manifest_path(snapshot)
    if manifest.is_file():
        expected = json.loads(manifest.read_text())["sha256"]
        if sha256(snapshot) != expected:
            raise BackupError(
                "snapshot does not match the checksum in its manifest (changed or truncated)"
            )
    return table_counts(snapshot)


def restore(snapshot: Path, db: Path, out: Path) -> Path | None:
    verify(snapshot)
    safety = backup(db, out, keep=0, label="pre-restore") if db.is_file() else None
    temporary = db.with_name(db.name + ".restoring")
    _copy(snapshot, temporary)
    if integrity(temporary) != "ok":
        temporary.unlink()
        raise BackupError(
            "the restored copy failed integrity_check; the database was not touched"
        )
    # A write-ahead log left from the old file must not be replayed onto the restored one.
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    os.replace(temporary, db)
    return safety


def _summary(counts: dict[str, int]) -> str:
    return f"{len(counts)} tables, {sum(counts.values())} rows"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--db", default=os.getenv("CP_DB"))
    p_backup.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p_backup.add_argument(
        "--keep", type=int, default=7, help="regular snapshots to keep (0 = all)"
    )
    p_verify = sub.add_parser("verify")
    p_verify.add_argument("snapshot", type=Path)
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("snapshot", type=Path)
    p_restore.add_argument("--db", default=os.getenv("CP_DB"))
    p_restore.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="where the pre-restore copy goes"
    )
    p_restore.add_argument(
        "--yes", action="store_true", help="confirm that the server is stopped"
    )
    args = parser.parse_args(argv[1:])

    try:
        if args.command == "verify":
            print(f"ok {args.snapshot.name}: {_summary(verify(args.snapshot))}")
            return 0
        if not args.db:
            print("pass --db or set CP_DB to the SQLite file the API uses")
            return 2
        db = Path(args.db)
        if args.command == "backup":
            snapshot = backup(db, args.out, args.keep)
            print(f"ok {snapshot.name}: {_summary(table_counts(snapshot))}")
            return 0
        if not args.yes:
            print(
                "restore replaces the database: stop the server, then run again with --yes"
            )
            return 2
        safety = restore(args.snapshot, db, args.out)
        kept = f"; previous file kept as {safety.name}" if safety else ""
        print(
            f"ok restored {db.name} from {args.snapshot.name}: {_summary(table_counts(db))}{kept}"
        )
        print("start the server again to use the restored data")
        return 0
    except BackupError as error:
        print(f"error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
