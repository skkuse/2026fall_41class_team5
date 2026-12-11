import pytest

from app.db import config, migrate
from app.db.sql import postgres_ddl, postgres_sql, qmark_to_format, split_script


def _m(version, checksum):
    return migrate.Migration(version, "n", migrate.MIGRATIONS_DIR / f"{version}_n.sql", "", checksum)


def test_pending_detects_tampered_applied_migration():
    with pytest.raises(migrate.MigrationError):
        migrate.pending([_m("0001", "aaa")], {"0001": "bbb"})


def test_pending_lists_only_new_and_rejects_unknown_db_versions():
    assert [m.version for m in migrate.pending([_m("0001", "a"), _m("0002", "b")], {"0001": "a"})] == ["0002"]
    with pytest.raises(migrate.MigrationError):
        migrate.pending([_m("0001", "a")], {"0001": "a", "0009": "z"})


def test_runner_dry_run_without_dsn_touches_nothing(capsys, monkeypatch):
    monkeypatch.delenv("CP_PG_DSN", raising=False)
    assert migrate.main([]) == 0
    assert "dry-run" in capsys.readouterr().out


def test_default_backend_is_sqlite(monkeypatch):
    monkeypatch.delenv("CP_DB_BACKEND", raising=False)
    assert config.backend() == "sqlite"
    monkeypatch.setenv("CP_DB_BACKEND", "mysql")
    with pytest.raises(ValueError):
        config.backend()


def test_qmark_to_format():
    assert qmark_to_format("SELECT * FROM t WHERE a=? AND b='?%' AND c LIKE '%x'") == (
        "SELECT * FROM t WHERE a=%s AND b='?%%' AND c LIKE '%%x'"
    )


def test_postgres_ddl_translates_sqlite_autoincrement_only():
    assert postgres_ddl("id INTEGER PRIMARY KEY AUTOINCREMENT") == "id BIGSERIAL PRIMARY KEY"
    assert "INSERT OR IGNORE" in postgres_ddl("INSERT OR IGNORE INTO t VALUES (?)")


def test_postgres_sql_translates_idempotent_insert():
    assert postgres_sql("INSERT OR IGNORE INTO t(a) VALUES(?)") == "INSERT INTO t(a) VALUES(%s) ON CONFLICT DO NOTHING"


def test_split_script_preserves_quoted_semicolons():
    assert split_script("CREATE TABLE t (x TEXT); INSERT INTO t VALUES ('a;b');") == [
        "CREATE TABLE t (x TEXT)",
        "INSERT INTO t VALUES ('a;b')",
    ]


def test_postgres_backend_requires_explicit_dsn(monkeypatch):
    from app.db.connection import open_connection

    monkeypatch.setenv("CP_DB_BACKEND", "postgres")
    monkeypatch.delenv("CP_PG_DSN", raising=False)
    with pytest.raises(RuntimeError, match="CP_PG_DSN"):
        open_connection(":memory:")
