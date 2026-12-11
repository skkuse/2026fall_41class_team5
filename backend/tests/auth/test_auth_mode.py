"""X-Dev-User is accepted ONLY with CP_AUTH_MODE=dev-header AND CP_ENV=dev; /health tells the truth; misconfig fails closed."""

import pytest
from auth_helpers import API
from fastapi.testclient import TestClient

from app import services
from app.features.auth import config
from app.main import app, create_app


def _c(monkeypatch, env: str, mode: str | None):
    monkeypatch.setenv("CP_ENV", env)
    if mode is None:
        monkeypatch.delenv("CP_AUTH_MODE", raising=False)
    else:
        monkeypatch.setenv("CP_AUTH_MODE", mode)
    services.reset_cache()
    return TestClient(app, base_url="http://localhost")


def test_dev_header_works_only_in_explicit_dev_mode(monkeypatch):
    c = _c(monkeypatch, "dev", "dev-header")
    r = c.get(f"{API}/users/me", headers={"X-Dev-User": "demo-user"})
    assert r.status_code == 200 and r.json()["userId"] == "demo-user"
    assert c.get(f"{API}/health").json()["authentication"] == "dev-header"


def test_default_mode_is_session_and_ignores_header(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_DB", str(tmp_path / "x.sqlite"))
    c = _c(monkeypatch, "dev", None)
    assert config.auth_mode() == "session"
    r = c.get(f"{API}/users/me", headers={"X-Dev-User": "demo-user"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_INVALID"
    assert c.get(f"{API}/health").json()["authentication"] == "session"
    assert c.get(f"{API}/health").json()["modes"]["auth"] == "real"


@pytest.mark.parametrize("env", ["demo", "prod"])
def test_header_rejected_in_demo_and_prod_even_if_dev_header_requested(monkeypatch, tmp_path, env):
    monkeypatch.setenv("CP_DB", str(tmp_path / "x.sqlite"))
    c = _c(monkeypatch, env, "dev-header")
    for path in ("/users/me", "/admin/crawl-targets", "/notifications"):
        r = c.get(f"{API}{path}", headers={"X-Dev-User": "demo-admin"})
        assert r.status_code == 401, (env, path)
    h = c.get(f"{API}/health").json()
    assert h["authentication"] == "session"  # truthful: header is NOT accepted


@pytest.mark.parametrize("env", ["demo", "prod"])
def test_startup_refuses_dev_header_outside_dev(monkeypatch, env):
    monkeypatch.setenv("CP_ENV", env)
    monkeypatch.setenv("CP_AUTH_MODE", "dev-header")
    with pytest.raises(RuntimeError, match="dev-header"):
        create_app()


@pytest.mark.parametrize(("env", "mode"), [("staging", "session"), ("dev", "none"), ("dev", "jwt")])
def test_startup_fails_closed_on_unknown_values(monkeypatch, env, mode):
    monkeypatch.setenv("CP_ENV", env)
    monkeypatch.setenv("CP_AUTH_MODE", mode)
    with pytest.raises(RuntimeError):
        create_app()


def test_dev_session_mode_has_no_demo_seed(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_DB", str(tmp_path / "x.sqlite"))
    c = _c(monkeypatch, "dev", "session")
    r = c.post(f"{API}/auth/login", json={"email": "student@skku.edu", "password": "123456"})
    assert r.status_code == 401
