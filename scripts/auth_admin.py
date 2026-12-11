#!/usr/bin/env python3
"""Operator tool: grant or revoke the admin role of an existing account in the auth database (CP_DB).

    CP_DB=backend/dev.sqlite backend/.venv/bin/python scripts/auth_admin.py promote user@example.com
    CP_DB=backend/dev.sqlite backend/.venv/bin/python scripts/auth_admin.py demote user@example.com

Roles live only in the server-side user record (NFR-SEC-02); there is no API to change them.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.features.auth.service import Service  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("promote", "demote"):
        print(__doc__)
        return 2
    if not os.getenv("CP_DB"):
        print(
            "CP_DB must point at the SQLite file used by the API (an in-memory DB would change nothing)."
        )
        return 2
    try:
        Service().set_role(argv[2], "admin" if argv[1] == "promote" else "student")
    except LookupError:
        print("no such account")
        return 1
    print(f"{argv[1]}d {argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
