"""Validate and load the Everytime catalog without retaining raw payloads."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path

FILES = (
    "README.md",
    "subjects.csv",
    "timeplaces.csv",
    "categories.csv",
    "category_subjects.csv",
    "everytime_subjects.json",
)
SCHEMAS = {
    "subjects.csv": {
        "subject_id",
        "code",
        "course_code",
        "section",
        "name",
        "professor",
        "credit",
        "lecture_id",
    },
    "timeplaces.csv": {
        "subject_id",
        "seq",
        "day",
        "day_name",
        "start",
        "end",
        "start_time",
        "end_time",
        "place",
    },
    "categories.csv": {"category_id", "category_name"},
    "category_subjects.csv": {"category_id", "subject_id"},
}


def _sha(path: Path) -> dict:
    data = path.read_bytes()
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "encoding": "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8",
    }


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _validate(src: Path) -> dict[str, int]:
    counts = {}
    for name, fields in SCHEMAS.items():
        rows = _rows(src / name)
        if not fields <= set(rows[0] if rows else ()):
            raise ValueError(f"{name}: missing required fields")
        ids = {
            "subjects.csv": "subject_id",
            "timeplaces.csv": "subject_id",
            "categories.csv": "category_id",
            "category_subjects.csv": "subject_id",
        }
        if name in ("subjects.csv", "categories.csv"):
            key = ids[name]
            vals = [r.get(key, "").strip() for r in rows]
            if any(not v for v in vals):
                raise ValueError(f"{name}: missing {key}")
            if len(vals) != len(set(vals)):
                raise ValueError(f"{name}: duplicate {key}")
        counts[name] = len(rows)
    readme = (src / "README.md").read_text(encoding="utf-8")
    for label, expected, name in (
        ("분반", counts["subjects.csv"], "subjects.csv"),
        ("시간 블록", counts["timeplaces.csv"], "timeplaces.csv"),
    ):
        match = re.search(label + r"\s*(\d[\d,]*)", readme)
        if match and int(match.group(1).replace(",", "")) != expected:
            raise ValueError(f"README count mismatch: {name}")
    return counts


def _db(path: Path, src: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
      CREATE TABLE IF NOT EXISTS courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT, professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER, start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL, PRIMARY KEY(category_id, subject_id));
    """)
    section_columns = {row[1] for row in con.execute("PRAGMA table_info(sections)")}
    for column in ("course_code", "code", "section", "name", "professor", "credit", "lecture_id", "source", "type", "target"):
        if column not in section_columns:
            declaration = "REAL" if column == "credit" else "TEXT"
            if column == "source":
                declaration = "TEXT NOT NULL DEFAULT 'everytime_2026-2'"
            con.execute(f"ALTER TABLE sections ADD COLUMN {column} {declaration}")
    con.execute("DELETE FROM courses")
    con.execute("DELETE FROM sections")
    con.execute("DELETE FROM timeplaces")
    con.execute("DELETE FROM categories")
    con.execute("DELETE FROM category_subjects")
    subjects = _rows(src / "subjects.csv")
    con.executemany(
        "INSERT INTO courses VALUES (?,?,?)",
        {(r["course_code"], r["name"], "everytime_2026-2") for r in subjects},
    )
    con.executemany(
        "INSERT INTO sections (subject_id,course_code,code,section,name,professor,credit,lecture_id,source,type,target) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                r["subject_id"],
                r["course_code"],
                r.get("code"),
                r.get("section"),
                r["name"],
                r.get("professor") or None,
                float(r["credit"] or 0),
                r.get("lecture_id") or None,
                "everytime_2026-2",
                r.get("type") or None,
                r.get("target") or None,
            )
            for r in subjects
        ],
    )
    con.executemany(
        "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            tuple(
                r.get(k)
                for k in (
                    "subject_id",
                    "seq",
                    "day",
                    "day_name",
                    "start",
                    "end",
                    "start_time",
                    "end_time",
                    "place",
                )
            )
            + ("everytime_2026-2",)
            for r in _rows(src / "timeplaces.csv")
        ],
    )
    con.executemany(
        "INSERT INTO categories VALUES (?,?,?)",
        [
            (r["category_id"], r.get("category_name"), "everytime_2026-2")
            for r in _rows(src / "categories.csv")
        ],
    )
    con.executemany(
        "INSERT INTO category_subjects VALUES (?,?,?)",
        [
            (r["category_id"], r["subject_id"], "everytime_2026-2")
            for r in _rows(src / "category_subjects.csv")
        ],
    )
    con.commit()
    con.close()


def ingest_catalog(src: Path, out: Path) -> dict:
    src, out = Path(src), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest_dir = out / "manifest"
    manifest_dir.mkdir(exist_ok=True)
    files = {name: _sha(src / name) for name in FILES}
    manifest = {"source": "everytime_2026-2", "files": files, "counts": _validate(src), "sections_columns": ["subject_id", "course_code", "code", "section", "name", "professor", "credit", "lecture_id", "source", "type", "target"]}
    target = manifest_dir / "catalog-manifest.json"
    if (
        target.exists()
        and json.loads(target.read_text(encoding="utf-8")).get("files") == files
        and json.loads(target.read_text(encoding="utf-8")).get("sections_columns") == manifest["sections_columns"]
    ):
        return {"status": "unchanged", **manifest}
    _db(out / "catalog.db", src)
    target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"status": "written", **manifest}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--src", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(ingest_catalog(args.src, args.out), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
