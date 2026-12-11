"""Fixtures + helpers for the real-auth tests (file-backed SQLite in tmp_path, dev outbox, no network).

Not a conftest.py: a second `conftest` module would shadow tests/conftest.py for `from conftest import ...`.
"""

import json
import re

import pytest
from fastapi.testclient import TestClient

from app import services
from app.features.auth import store as auth_store
from app.main import app

API = "/api/v1"
PW = "Abcdef1!x"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_AUTH_MODE", "session")
    monkeypatch.setenv("CP_DB", str(tmp_path / "auth.sqlite"))
    monkeypatch.setenv("CP_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setenv("CP_EMAIL_MODE", "outbox")
    monkeypatch.delenv("CP_AUTH_SECRET", raising=False)
    services.reset_cache()
    auth_store.reset_connections()
    yield tmp_path
    services.reset_cache()
    auth_store.reset_connections()


@pytest.fixture
def client(env):
    # a fresh client per test; http://testserver is not localhost, so use an explicit local base URL
    return TestClient(app, base_url="http://localhost")


def restart():
    """Simulate an API restart: drop every in-process cache, keep the SQLite file and outbox."""
    from app import services
    from app.features.auth import store as auth_store

    services.reset_cache()
    auth_store.reset_connections()


def last_code(tmp_path, email: str) -> str:
    files = sorted((tmp_path / "outbox").glob("*.json"))
    for f in reversed(files):
        msg = json.loads(f.read_text())
        if msg["to"] == email:
            return re.search(r"\b(\d{6})\b", msg["body"]).group(1)
    raise AssertionError(f"no mail for {email}")


def signup(client, tmp_path, email="kim@skku.edu", password=PW, origin=True):
    r = client.post(f"{API}/auth/email-codes", json={"email": email, "purpose": "signup"})
    assert r.status_code == 201, r.text
    code = last_code(tmp_path, email)
    return client.post(f"{API}/auth/signup", json={"email": email, "code": code, "password": password})


def login(client, email="kim@skku.edu", password=PW):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}
