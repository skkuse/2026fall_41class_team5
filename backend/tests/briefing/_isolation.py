"""Briefing tests never read the developer's private_data/notices.db unless a test points CP_NOTICES_DB at a fixture,
and do not teach the process-wide preference memory unless a test turns learning on (CP_BRIEFING_LEARN)."""

import pytest


@pytest.fixture(autouse=True)
def _no_private_notices(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent-notices.db"))
    monkeypatch.setenv("CP_BRIEFING_LEARN", "0")
