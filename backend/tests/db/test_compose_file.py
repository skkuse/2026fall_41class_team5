"""The throwaway PostgreSQL Compose file must work on any teammate's machine."""

from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.pg.yml"


def test_compose_file_has_no_machine_specific_host_path():
    text = COMPOSE.read_text(encoding="utf-8")

    assert "/Users/" not in text and "/home/" not in text
    assert "cp-pg-migration-test-data:/var/lib/postgresql/data" in text
    assert "127.0.0.1:55432:5432" in text
