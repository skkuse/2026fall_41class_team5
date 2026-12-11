import sqlite3

import pytest
from _isolation import _no_private_notices  # noqa: E402,F401
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db as memory_db
from app.main import app

API = "/api/v1"
NEW_USER = "new-shared-db-user"


def _onboarding_body() -> dict:
    return {
        "department": "소프트웨어학과",
        "admissionYear": 2026,
        "residence": "commute",
        "commuteMinutes": 40,
        "interests": ["ai_data"],
    }


@pytest.mark.parametrize("first", ["briefing", "profile"])
def test_real_features_share_p4_users_store_in_either_init_order(tmp_path, monkeypatch, first):
    db_path = tmp_path / "shared.db"
    monkeypatch.setenv("CP_MODE", "fake")
    monkeypatch.setenv("CP_BRIEFING_MODE", "real")
    monkeypatch.setenv("CP_PROFILE_MODE", "real")
    monkeypatch.setenv("CP_ACTIVITY_MODE", "real")
    monkeypatch.setenv("CP_DB", str(db_path))
    services.reset_cache()
    memory_db.reset()
    state.reset()

    with TestClient(app) as client:
        if first == "briefing":
            assert client.get(f"{API}/briefings/today", headers={"X-Dev-User": NEW_USER}).status_code == 409
            with sqlite3.connect(db_path) as connection:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
            assert {"user_id", "onboarding_done", "department"}.issubset(columns)
        else:
            assert client.get(f"{API}/users/me", headers={"X-Dev-User": NEW_USER}).status_code == 200

        headers = {"X-Dev-User": NEW_USER}
        assert client.get(f"{API}/briefings/today", headers=headers).status_code == 409
        assert client.post(f"{API}/onboarding/complete", headers=headers, json=_onboarding_body()).status_code == 200
        assert client.get(f"{API}/briefings/today", headers=headers).status_code == 200
        assert client.get(f"{API}/activities/recommendations", headers=headers).status_code == 200
