import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[3]))

from tools.ingest.ingest_catalog import ingest_catalog

from app.features.catalog.repository import CatalogRepository


def _fixture(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "README.md").write_text("규모: 카테고리 1개, 분반 1개, 시간 블록 1개\n", encoding="utf-8")

    def write(name, fields, rows):
        with (src / name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    write(
        "subjects.csv",
        ["subject_id", "code", "course_code", "section", "name", "professor", "credit", "lecture_id"],
        [
            {
                "subject_id": "s1",
                "code": "C101-01",
                "course_code": "C101",
                "section": "01",
                "name": "Data",
                "professor": "Kim",
                "credit": "3",
                "lecture_id": "l1",
            }
        ],
    )
    write(
        "timeplaces.csv",
        ["subject_id", "seq", "day", "day_name", "start", "end", "start_time", "end_time", "place"],
        [
            {
                "subject_id": "s1",
                "seq": "1",
                "day": "0",
                "day_name": "월",
                "start": "108",
                "end": "118",
                "start_time": "09:00",
                "end_time": "09:50",
                "place": "Room",
            }
        ],
    )
    write("categories.csv", ["category_id", "category_name"], [{"category_id": "cat1", "category_name": "CS"}])
    write("category_subjects.csv", ["category_id", "subject_id"], [{"category_id": "cat1", "subject_id": "s1"}])
    (src / "everytime_subjects.json").write_text("{}", encoding="utf-8")
    return src


def test_ingest_is_idempotent_and_repository_searches(tmp_path):
    out = tmp_path / "out"
    src = _fixture(tmp_path)
    first = ingest_catalog(src, out)
    second = ingest_catalog(src, out)
    assert first["status"] == "written"
    assert second["status"] == "unchanged"
    repo = CatalogRepository(out / "catalog.db")
    assert repo.search(name="data")[0]["subject_id"] == "s1"
    assert repo.sections("s1")[0]["start_time"] == "09:00"


def test_ingest_keeps_section_columns_and_loads_type_target(tmp_path):
    out = tmp_path / "out"
    src = _fixture(tmp_path)
    rows = list(csv.DictReader((src / "subjects.csv").open(encoding="utf-8-sig")))
    rows[0]["type"] = "전공핵심"
    rows[0]["target"] = "소프트웨어학과"
    with (src / "subjects.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[*rows[0]])
        writer.writeheader()
        writer.writerows(rows)
    ingest_catalog(src, out)
    repo = CatalogRepository(out / "catalog.db")
    section = repo.search(name="data")[0]
    assert section["type"] == "전공핵심"
    assert section["target"] == "소프트웨어학과"


def test_ingest_migrates_existing_sections_without_dropping_columns(tmp_path):
    out = tmp_path / "out"
    src = _fixture(tmp_path)
    out.mkdir()
    import sqlite3

    db = sqlite3.connect(out / "catalog.db")
    db.execute("CREATE TABLE sections (subject_id TEXT PRIMARY KEY, legacy TEXT)")
    db.commit()
    db.close()
    ingest_catalog(src, out)
    columns = {row[1] for row in sqlite3.connect(out / "catalog.db").execute("PRAGMA table_info(sections)")}
    assert {"legacy", "type", "target", "source"} <= columns
