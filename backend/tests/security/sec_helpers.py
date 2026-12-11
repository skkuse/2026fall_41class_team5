"""Security suite fixtures (not a conftest.py: it would shadow tests/conftest.py): reuse tests/auth helpers; real (persisting) mode over a tmp SQLite file; no network."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "auth"))

from auth_helpers import bearer, env, signup  # noqa: E402,F401  (env is a fixture)

from app.fakes import state  # noqa: E402
from app.features.memory import db  # noqa: E402
from app.main import app  # noqa: E402

PROFILE = {
    "department": "소프트웨어학과",
    "admissionYear": 2024,
    "residence": "commute",
    "commuteMinutes": 30,
    "interests": ["ai_data"],
    "hobbies": [],
    "goals": [],
}


@pytest.fixture
def real(env, monkeypatch):  # noqa: F811
    """Session auth + CP_MODE=real: every persisted store writes to env/auth.sqlite."""
    from app import services

    monkeypatch.setenv("CP_MODE", "real")
    services.reset_cache()
    db.reset()
    state.reset()
    yield env
    services.reset_cache()
    db.reset()
    state.reset()


@pytest.fixture
def client(env):  # noqa: F811
    return TestClient(app, base_url="http://localhost")


@pytest.fixture
def rclient(real):
    return TestClient(app, base_url="http://localhost")


def make_user(client, tmp_path, email):
    """Sign up and return (userId, bearer headers); the cookie jar is cleared so only the bearer authenticates."""
    s = signup(client, tmp_path, email).json()
    client.cookies.clear()
    return s["user"]["userId"], bearer(s["accessToken"])
