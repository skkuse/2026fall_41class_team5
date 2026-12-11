"""Steps 3-4: parse review pages locally, map them to the catalog, write private_data/reviews.db + manifest.

Raw review text goes ONLY into private_data/reviews.db (gitignored). stdout shows counts only.
Idempotent: a page is parsed once per (sha256, parser version); normalized copies are written once.

  python -I -m tools.ingest.ingest_reviews --raw-root <data dir> --catalog <subjects.csv> --out private_data
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from .catalog_match import CatalogIndex, CatalogSource, MatchResult, SubjectsCsvCatalog
from .inventory_reviews import FileRec, build_inventory
from .reviews_lib import (
    PARSER_VERSION,
    classify_parse,
    clean_name,
    norm_key,
    parse_filename,
    parse_review_html,
    review_fingerprint,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
  sha256 TEXT PRIMARY KEY, parser_version TEXT NOT NULL, parse_status TEXT NOT NULL,
  lecture_id TEXT, title_name TEXT, avg_rating REAL, avg_rating_stars REAL, n_reviews INTEGER NOT NULL,
  count_multiple_of_20 INTEGER NOT NULL, parsed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, page_sha256 TEXT NOT NULL REFERENCES pages(sha256), idx INTEGER NOT NULL,
  semester_text TEXT, year INTEGER, term TEXT, rating REAL, upvotes INTEGER, text TEXT NOT NULL,
  fingerprint TEXT);
CREATE INDEX IF NOT EXISTS reviews_page ON reviews(page_sha256);
CREATE TABLE IF NOT EXISTS files (
  origin TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER NOT NULL, normalized_path TEXT NOT NULL,
  grammar TEXT, college_no INTEGER, college TEXT, department TEXT, course_name TEXT, codes TEXT, professor TEXT,
  lecture_key TEXT, map_status TEXT, map_method TEXT, map_confidence REAL, map_lecture_id TEXT, map_candidates TEXT);
"""


def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    columns = {r[1] for r in con.execute("PRAGMA table_info(reviews)")}
    if "fingerprint" not in columns:
        con.execute("ALTER TABLE reviews ADD COLUMN fingerprint TEXT")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS reviews_fingerprint ON reviews(fingerprint)")
    return con


def _normalized_rel(rec: FileRec, taken: dict[str, str]) -> str:
    comp = [clean_name(p) for p in PurePosixPath(rec.rel_path).parts]
    slug = clean_name(rec.container.split(":", 1)[1])
    rel = str(PurePosixPath("normalized", slug, *comp))
    if taken.get(rel, rec.sha256) != rec.sha256:  # name collision between different contents
        p = PurePosixPath(rel)
        rel = str(p.with_name(f"{p.stem}__{rec.sha256[:8]}{p.suffix}"))
    taken[rel] = rec.sha256
    return rel


def _store_page(con: sqlite3.Connection, sha: str, text: str, size: int, now: str) -> str:
    row = con.execute("SELECT parser_version, parse_status FROM pages WHERE sha256=?", (sha,)).fetchone()
    if row and row[0] == PARSER_VERSION:
        return row[1]
    page = None
    if size:
        try:
            page = parse_review_html(text)
        except Exception:  # noqa: BLE001 - recorded as parse_fail, never fatal
            page = None
    status = classify_parse(size, text, page)
    con.execute("DELETE FROM reviews WHERE page_sha256=? AND fingerprint IS NULL", (sha,))
    n = len(page.reviews) if page else 0
    con.execute(
        "INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            sha,
            PARSER_VERSION,
            status,
            page.lecture_id if page else None,
            page.title_name if page else None,
            page.avg_rating if page else None,
            page.avg_rating_from_stars if page else None,
            n,
            int(n > 0 and n % 20 == 0),
            now,
        ),
    )
    if page and status == "ok":
        con.executemany(
            "INSERT OR IGNORE INTO reviews(page_sha256, idx, semester_text, year, term, rating, upvotes, text, fingerprint) VALUES (?,?,?,?,?,?,?,?,?)",
            [
                (sha, i, r.semester_text, r.year, r.term, r.rating, r.upvotes, r.text,
                 review_fingerprint(page.lecture_id, r.text, r.semester_text, r.year, r.term, r.rating))
                for i, r in enumerate(page.reviews)
            ],
        )
    return status


def run(raw_root: Path, out_dir: Path, catalog: CatalogSource, now: str | None = None) -> dict:
    out_dir = Path(out_dir)
    (out_dir / "manifest").mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(UTC).isoformat(timespec="seconds")
    inv = build_inventory(Path(raw_root), out_dir)
    recs: list[FileRec] = [f for f in inv["files"] if f.rel_path.endswith(".txt")]
    index = CatalogIndex(catalog)
    con = _connect(out_dir / "reviews.db")
    taken: dict[str, str] = {}
    first_origin: dict[str, str] = {}
    entries = []
    parse_cache: dict[str, str] = {}
    for rec in recs:
        origin = f"{rec.container}/{rec.rel_path}"
        norm_rel = _normalized_rel(rec, taken)
        dest = out_dir / norm_rel
        if not dest.exists() or dest.stat().st_size != rec.size:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rec.abs_path, dest)
        if rec.sha256 not in parse_cache:
            text = Path(rec.abs_path).read_text(encoding="utf-8", errors="replace") if rec.size else ""
            parse_cache[rec.sha256] = _store_page(con, rec.sha256, text, rec.size, now)
        status = parse_cache[rec.sha256]
        fn = parse_filename(PurePosixPath(rec.rel_path).stem)
        page = con.execute("SELECT lecture_id, title_name FROM pages WHERE sha256=?", (rec.sha256,)).fetchone()
        html_lid, title = (page or (None, None))[0], (page or (None, None))[1]
        lid = html_lid or fn["lecture_id_fn"]
        name = fn["course_name"] or title
        m = index.match(lid, fn["codes"], fn["professor"], name)
        if status == "non_html":
            m = MatchResult("not_applicable", note="plain-text list/index file, not a review page")
        if status == "non_html":
            key = None
        elif lid:
            key = f"lec:{lid}"
        elif m.lecture_id:
            key = f"lec:{m.lecture_id}"
        elif fn["course_name"] and fn["professor"]:
            key = f"np:{norm_key(fn['course_name'])}|{norm_key(fn['professor'])}"
        else:
            key = None
        dup_of = first_origin.setdefault(rec.sha256, origin)
        recovery_status = (
            "DUPLICATE" if dup_of != origin else
            "RENAME_REQUIRED" if fn["grammar"] == "everytime-id" and status in ("ok", "no_reviews") else
            "REUSABLE" if status in ("ok", "no_reviews") else
            "PARTIAL" if status == "parse_fail" else
            "INVALID" if status in ("empty_file", "non_html") else
            "UNVERIFIED"
        )
        entries.append(
            {
                "origin": origin,
                "source_kind": rec.container.split(":", 1)[0],
                "sha256": rec.sha256,
                "size": rec.size,
                "normalized_path": norm_rel,
                "duplicate_of": None if dup_of == origin else dup_of,
                "recovery_status": recovery_status,
                "parse_status": status,
                "filename": {k: v for k, v in fn.items() if k not in ("lecture_id_fn", "snapshot_ts")},
                "lecture_id_html": html_lid,
                "lecture_id_filename": fn["lecture_id_fn"],
                "lecture_key": key,
                "mapping": {
                    "status": m.status,
                    "method": m.method,
                    "confidence": m.confidence,
                    "catalog_lecture_id": m.lecture_id,
                    "candidates": m.candidates,
                    "note": m.note,
                },
                "completeness": "unverified",
            }
        )
        con.execute(
            "INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                origin,
                rec.sha256,
                rec.size,
                norm_rel,
                fn["grammar"],
                fn["college_no"],
                fn["college"],
                fn["department"],
                fn["course_name"],
                json.dumps(fn["codes"], ensure_ascii=False) if fn["codes"] else None,
                fn["professor"],
                key,
                m.status,
                m.method,
                m.confidence,
                m.lecture_id,
                json.dumps(m.candidates),
            ),
        )
    con.commit()
    con.close()
    summary = summarize(entries, index, inv["summary"])
    manifest = {"generated_at": now, "parser_version": PARSER_VERSION, "summary": summary, "files": entries}
    (out_dir / "manifest" / "reviews-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    write_mapping_reports(out_dir, entries)
    return summary


def summarize(entries: list[dict], index: CatalogIndex, inv_summary: dict) -> dict:
    by_sha = {e["sha256"]: e for e in entries}
    keys = {e["lecture_key"] for e in entries if e["lecture_key"]}
    np_keys = {
        (norm_key(e["filename"]["course_name"]), norm_key(e["filename"]["professor"]))
        for e in entries
        if e["filename"].get("course_name") and e["filename"].get("professor")
    }
    mapped_keys = {e["mapping"]["catalog_lecture_id"] for e in entries if e["mapping"]["status"] == "mapped"}
    unique_status = Counter(e["parse_status"] for e in by_sha.values())
    return {
        "files_total": len(entries),
        "unique_contents_sha256": len(by_sha),
        "duplicate_files": len(entries) - len(by_sha),
        "by_source": dict(Counter(e["source_kind"] for e in entries)),
        "parse_status_files": dict(Counter(e["parse_status"] for e in entries)),
        "parse_status_unique_contents": dict(unique_status),
        "parse_ok_unique": unique_status.get("ok", 0),
        "parse_fail_unique": unique_status.get("parse_fail", 0),
        "unique_lecture_keys": len(keys),
        "unique_course_professor_from_filenames": len(np_keys),
        "mapping_status_files": dict(Counter(e["mapping"]["status"] for e in entries)),
        "mapping_method_files": dict(Counter(e["mapping"]["method"] for e in entries if e["mapping"]["method"])),
        "catalog_lectures_matched": len(mapped_keys),
        "catalog_lectures_total": index.unique_lectures,
        "completeness": "unverified",
        "inventory_totals": inv_summary["totals"],
    }


def write_mapping_reports(out_dir: Path, entries: list[dict]) -> None:
    def brief(e):
        return {
            "origin": e["origin"],
            "lecture_key": e["lecture_key"],
            "course_name": e["filename"].get("course_name"),
            "professor": e["filename"].get("professor"),
            "parse_status": e["parse_status"],
            "candidates": e["mapping"]["candidates"],
            "note": e["mapping"]["note"],
        }

    groups: dict[str, list] = defaultdict(list)
    for e in entries:
        if e["mapping"]["status"] != "mapped":
            groups[e["mapping"]["status"]].append(brief(e))
    for status in ("unmapped", "ambiguous"):
        (out_dir / "manifest" / f"mapping-{status}.json").write_text(
            json.dumps(groups.get(status, []), ensure_ascii=False, indent=1), encoding="utf-8"
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", required=True)
    ap.add_argument("--catalog", required=True, help="subjects.csv (read-only)")
    ap.add_argument("--out", default="private_data")
    a = ap.parse_args(argv)
    s = run(Path(a.raw_root), Path(a.out), SubjectsCsvCatalog(a.catalog))
    print(json.dumps(s, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
