"""Backend selection seam. Default stays SQLite (demo, DG-3); PostgreSQL is opt-in and not wired into any feature yet."""

import os

SQLITE = "sqlite"
POSTGRES = "postgres"


def backend() -> str:
    value = (os.getenv("CP_DB_BACKEND") or SQLITE).strip().lower()
    if value not in (SQLITE, POSTGRES):
        raise ValueError(f"CP_DB_BACKEND must be '{SQLITE}' or '{POSTGRES}', got {value!r}")
    return value


def pg_dsn() -> str | None:
    """DSN for migrations/load/tests only (CP_PG_DSN). Never logged."""
    return os.getenv("CP_PG_DSN") or None
