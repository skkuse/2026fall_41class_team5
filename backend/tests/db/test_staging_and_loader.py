"""Staging spec <-> migration 0003 <-> SQLite DDL consistency + loader behaviour (fake PG backed by sqlite)."""

import re
import sqlite3
from pathlib import Path

import load_from_sqlite as loader
import pytest
from tools.crawl.store import SCHEMA as NOTICES_DDL
from tools.ingest.ingest_reviews import SCHEMA as REVIEWS_DDL

from app.db import migrate, staging

ROOT = Path(__file__).resolve().parents[3]


def _catalog_ddl() -> str:
    src = (ROOT / "tools/ingest/ingest_catalog.py").read_text(encoding="utf-8")
    ddl = "\n".join(re.findall(r"CREATE TABLE IF NOT EXISTS [^;]+;", src))
    return ddl + "\nALTER TABLE sections ADD COLUMN type TEXT;\nALTER TABLE sections ADD COLUMN target TEXT;"


DDL = {"catalog": _catalog_ddl(), "reviews": REVIEWS_DDL, "notices": NOTICES_DDL}
KIND = {"INTEGER": "i", "REAL": "f", "TEXT": "t"}


def sqlite_columns(db: str, table: str) -> list[tuple[str, str]]:
    con = sqlite3.connect(":memory:")
    con.executescript(DDL[db])
    return [(r[1], KIND[r[2]]) for r in con.execute(f"PRAGMA table_info({table})")]


@pytest.mark.parametrize("t", staging.TABLES, ids=lambda t: f"{t.db}.{t.name}")
def test_spec_matches_sqlite_ddl_of_the_ingest_tools(t):
    assert list(t.columns) == sqlite_columns(t.db, t.name)


@pytest.mark.parametrize("t", staging.TABLES, ids=lambda t: f"{t.db}.{t.name}")
def test_spec_matches_migration_0003(t):
    sql = next(m.sql for m in migrate.discover() if m.version == "0003")
    body = re.search(rf"CREATE TABLE ingest\.{t.name} \((.*?)\n\);", sql, re.S).group(1)
    cols = [ln.split()[0].strip('"') for ln in body.split("\n") if ln.strip() and not ln.strip().startswith("PRIMARY")]
    assert cols == [c for c, _ in t.columns]


def make_sources(tmp_path) -> dict[str, Path]:
    paths = {}
    for db, ddl in DDL.items():
        p = tmp_path / f"{db}.db"
        con = sqlite3.connect(p)
        con.executescript(ddl)
        paths[db] = p
        con.commit()
        con.close()
    c = sqlite3.connect(paths["catalog"])
    c.execute("INSERT INTO courses VALUES ('AAA1001','가나다','t')")
    c.execute("INSERT INTO sections(subject_id,course_code,credit,source) VALUES ('s1','AAA1001',3.0,'t')")
    c.execute("INSERT INTO timeplaces VALUES ('s1','0',1,'월',540,600,'09:00','10:00','R1','t')")
    c.commit()
    r = sqlite3.connect(paths["reviews"])
    r.execute("INSERT INTO pages VALUES ('h1','v1','ok','L1','T',4.5,4.5,2,0,'2026-01-01')")
    r.execute("INSERT INTO reviews(page_sha256,idx,text,rating) VALUES ('h1',0,'x',4.0)")
    r.execute("INSERT INTO reviews(page_sha256,idx,text,rating) VALUES ('h1',1,'y',5.0)")
    r.commit()
    return paths


class FakePg:
    """psycopg-shaped connection on sqlite: `ingest.` becomes an attached db; %s -> ?."""

    def __init__(self, corrupt=False):
        self.con = sqlite3.connect(":memory:", isolation_level=None)
        self.con.execute("ATTACH ':memory:' AS ingest")
        for t in staging.TABLES:
            cols = ", ".join(f'"{c}"' for c, _ in t.columns)
            self.con.execute(f"CREATE TABLE ingest.{t.name} ({cols})")
        self.corrupt = corrupt
        self.con.execute("BEGIN")

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def _sql(self, s):
        return s.replace("%s", "?")

    def execute(self, sql, params=()):
        self.cur = self.con.execute(self._sql(sql), params)

    def executemany(self, sql, rows):
        rows = [r[:-1] + (r[-1] + "!",) if self.corrupt and isinstance(r[-1], str) else r for r in rows]
        self.con.executemany(self._sql(sql), rows)

    def fetchall(self):
        return self.cur.fetchall()

    def commit(self):
        self.con.execute("COMMIT")
        self.con.execute("BEGIN")

    def rollback(self):
        self.con.execute("ROLLBACK")
        self.con.execute("BEGIN")

    def close(self):
        pass


def test_dry_run_is_offline_and_prints_counts_only(tmp_path, capsys):
    paths = make_sources(tmp_path)
    assert loader.run(paths, None, False, None) == 0
    out = capsys.readouterr().out
    assert "catalog.courses" in out and "rows=1" in out and "가나다" not in out


def test_apply_is_idempotent_and_verified(tmp_path, capsys):
    paths = make_sources(tmp_path)
    pg = FakePg()
    assert loader.run(paths, "x", True, None, connect=lambda d: pg) == 0
    assert loader.run(paths, "x", True, None, connect=lambda d: pg) == 0  # second run: same result
    assert pg.con.execute("SELECT count(*) FROM ingest.reviews").fetchone()[0] == 2
    assert "MISMATCH" not in capsys.readouterr().out


def test_hash_mismatch_rolls_back(tmp_path, capsys):
    paths = make_sources(tmp_path)
    pg = FakePg(corrupt=True)
    assert loader.run(paths, "x", True, None, connect=lambda d: pg) == 1
    assert pg.con.execute("SELECT count(*) FROM ingest.courses").fetchone()[0] == 0
    assert "MISMATCH" in capsys.readouterr().out


def test_hash_is_order_independent_and_content_sensitive():
    t = staging.BY_NAME["categories"]
    a = staging.rows_hash(t, [("a", "x", "s"), ("b", "y", "s")])
    assert a == staging.rows_hash(t, [("b", "y", "s"), ("a", "x", "s")])
    assert a != staging.rows_hash(t, [("a", "x", "s"), ("b", "z", "s")])


def test_coerce_rejects_what_postgres_would_reject():
    assert staging.coerce("i", 3.0) == 3 and staging.coerce("i", "7") == 7
    with pytest.raises(ValueError):
        staging.coerce("i", "abc")
    with pytest.raises(ValueError):
        staging.coerce("t", b"\x00")
