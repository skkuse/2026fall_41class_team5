"""Live PostgreSQL tests. Skipped unless CP_PG_DSN is set (throwaway DB only, e.g. docker-compose.pg.yml).

test_schema_in_rolled_back_txn: runs every migration in one transaction and ROLLS BACK (leaves nothing).
test_runner_and_loader_commit: additionally needs CP_PG_ALLOW_DDL=1 (commits migrations + staging data).
"""

import os

import pytest

psycopg = pytest.importorskip("psycopg") if os.getenv("CP_PG_DSN") else None
pytestmark = pytest.mark.skipif(not os.getenv("CP_PG_DSN"), reason="CP_PG_DSN not set (live PostgreSQL tests)")

from app.db import migrate  # noqa: E402


@pytest.fixture
def conn():
    c = psycopg.connect(os.environ["CP_PG_DSN"])
    yield c
    c.rollback()
    c.close()


def test_schema_in_rolled_back_txn(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('schema_migrations')")
        if cur.fetchone()[0] is not None:
            pytest.skip("database already initialized; use a fresh throwaway DB for rollback-only schema coverage")
        for m in migrate.discover():
            cur.execute(m.sql)
        cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
        assert cur.fetchone()[0] >= 25
        cur.execute("SELECT count(*) FROM pg_indexes WHERE indexdef ILIKE '%hnsw%'")
        assert cur.fetchone()[0] == 2
        cur.execute("INSERT INTO users(email,password_hash) VALUES ('a@skku.edu','x') RETURNING user_id")
        uid = cur.fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute("SAVEPOINT s")
            cur.execute("INSERT INTO users(email,password_hash) VALUES ('a@example.com','x')")
        cur.execute("ROLLBACK TO SAVEPOINT s")
        cur.execute(
            "INSERT INTO episodic_events(user_id,event_type,target_type,target_id) VALUES (%s,'view','notice','1')",
            (uid,),
        )
        with pytest.raises(psycopg.errors.RaiseException):
            cur.execute("SAVEPOINT u")
            cur.execute("UPDATE episodic_events SET target_id='2'")
        cur.execute("ROLLBACK TO SAVEPOINT u")
    conn.rollback()


@pytest.mark.skipif(os.getenv("CP_PG_ALLOW_DDL") != "1", reason="set CP_PG_ALLOW_DDL=1 on a throwaway DB")
def test_runner_and_loader_commit(conn):
    assert migrate.apply(conn, migrate.discover()) is not None
    assert migrate.apply(conn, migrate.discover()) == []  # idempotent
