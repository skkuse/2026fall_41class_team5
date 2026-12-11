# ruff: noqa: F811
"""AuthN/AuthZ derived from the app's own OpenAPI: nothing is enumerated by hand."""

import re

import pytest
from fastapi.testclient import TestClient
from sec_helpers import PROFILE, client, env, make_user, rclient, real  # noqa: F401

from app import services
from app.main import app, create_app

API = "/api/v1"
PUBLIC = {  # intentionally unauthenticated: health + the auth bootstrap endpoints
    ("GET", "/health"),
    ("POST", "/auth/email-codes"),
    ("POST", "/auth/signup"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),  # idempotent revoke of the presented token; needs none
    ("POST", "/auth/password-reset"),
}
METHODS = ("get", "post", "put", "delete", "patch")


def operations():
    schema = app.openapi()
    out = []
    for path, item in schema["paths"].items():
        for m in METHODS:
            if m in item:
                out.append((m.upper(), path.removeprefix("/api/v1"), item[m]))
    return out


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


PROTECTED = [(m, p) for m, p, _ in operations() if (m, p) not in PUBLIC]
ADMIN = [(m, p) for m, p in PROTECTED if p.startswith("/admin/")]


def call(c, method, path, headers=None):
    return c.request(method, f"{API}{concrete(path)}", headers=headers or {}, json={} if method != "GET" else None)


def test_enumeration_is_not_vacuous():
    assert len(PROTECTED) >= 40 and len(ADMIN) >= 8
    assert {p for _, p in PROTECTED} >= {"/users/me", "/profile", "/chat/messages", "/notifications"}


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_every_protected_route_is_401_without_credentials(client, method, path):
    r = call(client, method, path)
    assert r.status_code == 401, (method, path, r.text)
    assert r.json()["error"]["code"] == "TOKEN_INVALID"


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_dev_header_and_forged_bearer_do_not_open_any_route(client, method, path):
    for h in ({"X-Dev-User": "demo-admin"}, {"Authorization": "Bearer forged"}, {"Authorization": "Bearer "}):
        assert call(client, method, path, h).status_code == 401, (method, path, h)


@pytest.mark.parametrize(("method", "path"), ADMIN)
def test_admin_routes_403_for_students_and_cannot_be_self_granted(client, env, method, path):
    _, h = make_user(client, env, "s@skku.edu")
    assert call(client, method, path, h).status_code == 403, (method, path)
    # claims in the request never grant the role
    claims = h | {"X-Dev-User": "demo-admin", "X-Role": "admin", "X-User-Role": "admin"}
    r = client.request(
        method, f"{API}{concrete(path)}?role=admin&userId=demo-admin", headers=claims, json={"role": "admin"}
    )
    assert r.status_code == 403, (method, path)


def test_no_endpoint_accepts_a_role_or_user_id_field():
    """Contract-level proof there is no self-grant surface: no request body/query schema names role/userId."""
    schema = app.openapi()
    bad = []
    for path, item in schema["paths"].items():
        for m, op in item.items():
            for p in op.get("parameters", []):
                if p["in"] == "query" and p["name"].lower() in {"role", "userid", "user_id"}:
                    bad.append((m, path, p["name"]))
            ref = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            name = ref.get("$ref", "").rsplit("/", 1)[-1]
            props = schema["components"]["schemas"].get(name, {}).get("properties", {})
            bad += [(m, path, k) for k in props if k.lower() in {"role", "userid", "user_id", "isadmin"}]
    assert not bad, bad


def test_role_comes_only_from_the_server_record(client, env):
    from app.features.auth.service import Service

    uid, h = make_user(client, env, "kim@skku.edu")
    assert client.get(f"{API}/admin/crawl-targets", headers=h).status_code == 403
    Service().set_role("kim@skku.edu", "admin")
    assert client.get(f"{API}/admin/crawl-targets", headers=h).status_code == 200  # same token, role re-read
    Service().set_role("kim@skku.edu", "student")
    assert client.get(f"{API}/admin/crawl-targets", headers=h).status_code == 403  # demotion is immediate


# ---- dev header gate ------------------------------------------------------------------------------
def _boot(monkeypatch, tmp_path, cp_env, mode):
    monkeypatch.setenv("CP_ENV", cp_env)
    monkeypatch.setenv("CP_AUTH_MODE", mode)
    monkeypatch.setenv("CP_DB", str(tmp_path / "x.sqlite"))
    services.reset_cache()
    return TestClient(app, base_url="http://localhost")


@pytest.mark.parametrize(
    ("cp_env", "mode", "accepted"),
    [("dev", "dev-header", True), ("dev", "session", False), ("demo", "session", False), ("prod", "session", False)],
)
def test_x_dev_user_matrix(monkeypatch, tmp_path, cp_env, mode, accepted):
    c = _boot(monkeypatch, tmp_path, cp_env, mode)
    r = c.get(f"{API}/users/me", headers={"X-Dev-User": "demo-user"})
    assert (r.status_code == 200) is accepted


@pytest.mark.parametrize("cp_env", ["demo", "prod"])
def test_app_refuses_to_start_with_dev_header_outside_dev(monkeypatch, cp_env):
    monkeypatch.setenv("CP_ENV", cp_env)
    monkeypatch.setenv("CP_AUTH_MODE", "dev-header")
    with pytest.raises(RuntimeError, match="dev-header"):
        create_app()


def test_dev_state_reset_needs_authentication(client):
    assert client.delete(f"{API}/dev/state").status_code == 401


# ---- user-id forgery -------------------------------------------------------------------------------
def test_user_id_in_body_query_path_or_header_never_selects_the_user(rclient, real):
    ua, ha = make_user(rclient, real, "a@skku.edu")
    ub, hb = make_user(rclient, real, "b@skku.edu")
    forged = {"userId": ub, "user_id": ub, "role": "admin"}
    # onboarding as A with B's id smuggled everywhere
    r = rclient.post(f"{API}/onboarding/complete?userId={ub}", headers=ha | {"X-Dev-User": ub}, json=PROFILE | forged)
    assert r.status_code in (200, 422), r.text
    if r.status_code == 200:
        assert rclient.get(f"{API}/users/me", headers=ha).json()["onboardingDone"] is True
    assert rclient.get(f"{API}/users/me", headers=hb).json()["onboardingDone"] is False
    assert rclient.get(f"{API}/profile?userId={ub}", headers=ha).json().get("residence") == "commute"
    assert rclient.get(f"{API}/profile", headers=hb).status_code == 409  # B never onboarded: A's data is not served
    for path in (f"/users/{ub}", f"/users/{ub}/profile", f"/profile/{ub}", f"/notifications/{ub}"):
        assert rclient.get(f"{API}{path}", headers=ha).status_code in (404, 405)


def test_onboarding_state_is_not_shared_after_forgery_attempt(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    ub, hb = make_user(rclient, real, "b@skku.edu")
    rclient.put(f"{API}/profile?userId={ub}", headers=ha | {"X-Dev-User": ub}, json=PROFILE | {"userId": ub})
    assert rclient.get(f"{API}/users/me", headers=hb).json()["userId"] == ub
    assert rclient.get(f"{API}/users/me", headers=hb).json()["onboardingDone"] is False
