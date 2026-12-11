"""Small SQL compatibility helpers shared by the demo stores.

SQLite remains the default.  The PostgreSQL adapter is deliberately tiny: it
only handles the qmark placeholder style used by the existing stores and the
SQLite DDL spellings that are safe to translate mechanically.  Feature code
must still use the shared ``db`` seam rather than opening a second connection.
"""

from __future__ import annotations

import re

_SQLITE_DDL_REWRITES = (
    (re.compile(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", re.I), "BIGSERIAL PRIMARY KEY"),
    (re.compile(r"\bINT\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", re.I), "BIGSERIAL PRIMARY KEY"),
)
_INSERT_IGNORE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", re.I)


def qmark_to_format(sql: str) -> str:
    """Convert `?` placeholders to `%s` (psycopg). Quoted literals are left alone; literal `%` is doubled."""
    out: list[str] = []
    quote: str | None = None
    for ch in sql:
        if quote:
            out.append("%%" if ch == "%" else ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append("%s")
        elif ch == "%":
            out.append("%%")
        else:
            out.append(ch)
    return "".join(out)


def postgres_sql(sql: str) -> str:
    """Convert placeholders and the generic idempotent SQLite insert form."""
    converted = qmark_to_format(sql)
    if _INSERT_IGNORE.match(converted):
        converted = _INSERT_IGNORE.sub("INSERT INTO ", converted, count=1)
        converted = f"{converted.rstrip().rstrip(';')} ON CONFLICT DO NOTHING"
    return converted


def postgres_ddl(sql: str) -> str:
    """Translate only known SQLite DDL spellings for psycopg execution."""
    for pattern, replacement in _SQLITE_DDL_REWRITES:
        sql = pattern.sub(replacement, sql)
    return sql


def split_script(script: str) -> list[str]:
    """Split a simple SQLite-style script without splitting quoted semicolons."""
    statements: list[str] = []
    start = 0
    quote: str | None = None
    for index, char in enumerate(script):
        if quote:
            if char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif char == ";":
            statement = script[start:index].strip()
            if statement:
                statements.append(statement)
            start = index + 1
    tail = script[start:].strip()
    if tail:
        statements.append(tail)
    return statements
