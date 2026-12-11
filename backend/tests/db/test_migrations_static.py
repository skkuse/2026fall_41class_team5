"""Offline checks of backend/migrations/*.sql (always run; no PostgreSQL needed)."""

import re

import pytest

from app.db import migrate

MIGS = migrate.discover()
ALL_SQL = "\n".join(re.sub(r"--.*", "", m.sql) for m in MIGS)  # comments stripped
SDD_TABLES = (
    "users auth_sessions email_verifications user_profiles onboarding_drafts completed_courses crawl_targets "
    "crawl_run_logs notices guide_cards courses graduation_rules activities timetables timetable_courses briefings "
    "episodic_events chat_logs review_cases knowledge_chunks push_subscriptions notification_logs audit_logs "
    "lecture_reviews review_summaries"
)


def _tables(sql: str) -> list[str]:
    return re.findall(r"CREATE TABLE\s+(?:IF NOT EXISTS\s+)?([a-z_.]+)", sql)


def test_versions_contiguous_and_named():
    assert [m.version for m in MIGS][:3] == ["0001", "0002", "0003"]


def test_sdd_core_has_the_25_tables():
    core = next(m for m in MIGS if m.version == "0002")
    assert set(_tables(core.sql)) == set(SDD_TABLES.split()) and len(_tables(core.sql)) == 25


def test_pgvector_columns_and_hnsw_indexes():
    assert "CREATE EXTENSION IF NOT EXISTS vector" in ALL_SQL
    assert len(re.findall(r"vector\(1536\)", ALL_SQL)) == 2  # knowledge_chunks, review_summaries
    assert len(re.findall(r"USING hnsw \(embedding vector_cosine_ops\)", ALL_SQL)) == 2


@pytest.mark.parametrize("bad", [r"AUTOINCREMENT", r"INSERT OR (REPLACE|IGNORE)", r"PRAGMA", r"\bdatetime\(", r"\?"])
def test_no_sqlite_isms(bad):
    code = ALL_SQL
    assert not re.search(bad, code, re.I)


def test_staging_is_isolated_in_ingest_schema():
    st = next(m for m in MIGS if m.version == "0003")
    assert all(t.startswith("ingest.") for t in _tables(st.sql))


def test_syntax_parses_with_postgres_parser():
    pglast = pytest.importorskip("pglast")  # optional: pip install pglast (libpg_query)
    for m in MIGS:
        assert pglast.parse_sql(m.sql), m.path.name
