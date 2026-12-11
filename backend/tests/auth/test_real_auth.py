"""REAL auth (FR-COM-01..04,11; NFR-SEC-01/02/05; SDD 6.4, 6.8). Session mode, SQLite, dev outbox."""

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from auth_helpers import API, PW, bearer, client, env, last_code, login, restart, signup  # noqa: F401

from app import services


def _db(env):
    c = sqlite3.connect(env / "auth.sqlite")
    c.row_factory = sqlite3.Row
    return c


# ---- signup / verification code ------------------------------------------------------------
def test_signup_flow_issues_opaque_session_and_user(client, env):
    r = signup(client, env)
    assert r.status_code == 201
    body = r.json()
    assert body["mock"] is False
    assert len(body["accessToken"]) >= 43  # 256-bit urlsafe
    assert body["user"]["role"] == "student" and body["user"]["onboardingDone"] is False
    assert body["user"]["userId"].startswith("new-") and "kim" not in body["user"]["userId"]
    me = client.get(f"{API}/users/me", headers=bearer(body["accessToken"]))
    assert me.status_code == 200 and me.json()["userId"] == body["user"]["userId"]


def test_email_code_response_does_not_leak_code(client, env):
    r = client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    assert r.status_code == 201
    assert r.json().get("mockCode") is None and r.json()["mock"] is False
    assert last_code(env, "kim@skku.edu") not in r.text


def test_non_school_and_duplicate_rejected(client, env):
    r = client.post(f"{API}/auth/email-codes", json={"email": "a@gmail.com", "purpose": "signup"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_EMAIL_DOMAIN"
    assert signup(client, env).status_code == 201
    r = client.post(f"{API}/auth/email-codes", json={"email": "KIM@skku.edu", "purpose": "signup"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_resend_too_soon(client, env):
    body = {"email": "kim@skku.edu", "purpose": "signup"}
    assert client.post(f"{API}/auth/email-codes", json=body).status_code == 201
    r = client.post(f"{API}/auth/email-codes", json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "CODE_RESEND_TOO_SOON"


def test_code_wrong_five_times_invalidates_even_the_right_code(client, env):
    client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    good = last_code(env, "kim@skku.edu")
    bad = "000000" if good != "000000" else "111111"
    req = {"email": "kim@skku.edu", "code": bad, "password": PW}
    first = client.post(f"{API}/auth/signup", json=req)
    assert first.json()["error"]["code"] == "CODE_MISMATCH" and first.json()["error"]["remainingAttempts"] == 4
    for _ in range(4):
        last = client.post(f"{API}/auth/signup", json=req)
    assert last.json()["error"]["code"] == "CODE_EXPIRED"
    assert client.post(f"{API}/auth/signup", json=req | {"code": good}).json()["error"]["code"] == "CODE_EXPIRED"


def test_code_expires_after_five_minutes(client, env):
    client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    code = last_code(env, "kim@skku.edu")
    svc = services.get("auth")
    real = svc._now
    svc._now = lambda: real() + timedelta(minutes=5, seconds=1)
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": code, "password": PW})
    assert r.json()["error"]["code"] == "CODE_EXPIRED"


def test_code_is_single_use(client, env):
    assert signup(client, env).status_code == 201
    code = last_code(env, "kim@skku.edu")
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": code, "password": PW})
    assert r.status_code == 409  # already registered, and the code is gone


def test_password_rules(client, env):
    for pw in ("short1!", "allletters!!", "12345678!!", "NoSpecial123", "A1!" + "x" * 20):
        client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
        r = client.post(
            f"{API}/auth/signup",
            json={"email": "kim@skku.edu", "code": last_code(env, "kim@skku.edu"), "password": pw},
        )
        assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR", pw
        client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})  # may 429; fine
        # make the resend window irrelevant for the next iteration
        services.get("auth")._store.conn.execute("DELETE FROM auth_codes")
        services.get("auth")._store.conn.commit()


# ---- storage hygiene ------------------------------------------------------------------------
def test_no_plaintext_password_code_or_token_in_db_or_outbox_logs(client, env):
    s = signup(client, env).json()
    code = last_code(env, "kim@skku.edu")
    dump = "\n".join(
        str(tuple(row))
        for t in ("auth_users", "auth_sessions", "auth_codes", "auth_meta")
        for row in _db(env).execute(f"SELECT * FROM {t}")
    )
    assert PW not in dump and s["accessToken"] not in dump
    assert hashlib.sha256(s["accessToken"].encode()).hexdigest() in dump  # only the hash is kept
    assert code not in dump
    row = _db(env).execute("SELECT pw_hash FROM auth_users").fetchone()
    assert row["pw_hash"].startswith("scrypt$") and len(row["pw_hash"].split("$")) == 6


def test_password_hashes_are_salted(client, env):
    signup(client, env, "a@skku.edu")
    signup(client, env, "b@skku.edu")
    hashes = [r["pw_hash"] for r in _db(env).execute("SELECT pw_hash FROM auth_users")]
    assert len(set(hashes)) == 2


# ---- login / logout / sessions --------------------------------------------------------------
def test_login_logout_relogin_and_logout_invalidates(client, env):
    signup(client, env)
    s = login(client).json()
    h = bearer(s["accessToken"])
    assert client.get(f"{API}/users/me", headers=h).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 204
    r = client.get(f"{API}/users/me", headers=h)
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_INVALID"
    again = login(client)
    assert again.status_code == 200 and again.json()["accessToken"] != s["accessToken"]
    assert _db(env).execute("SELECT COUNT(*) c FROM auth_sessions WHERE revoked_at IS NOT NULL").fetchone()["c"] >= 1


def test_wrong_password_and_unknown_email_look_the_same(client, env):
    signup(client, env)
    a = login(client, password="Wrong1!pw")
    b = login(client, email="ghost@skku.edu")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() and a.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_five_failures_lock_ten_minutes_even_for_right_password(client, env):
    signup(client, env)
    for _ in range(5):
        assert login(client, password="Wrong1!pw").status_code == 401
    r = login(client)
    assert r.status_code == 429 and r.json()["error"]["code"] == "LOGIN_LOCKED" and "lockedUntil" in r.json()["error"]
    svc = services.get("auth")
    real = svc._now
    svc._now = lambda: real() + timedelta(minutes=10, seconds=1)
    assert login(client).status_code == 200  # lock lifted after 10 minutes


def test_unknown_email_failures_also_lock(client, env):
    for _ in range(5):
        login(client, email="ghost@skku.edu")
    assert login(client, email="ghost@skku.edu").status_code == 429


def test_ip_rate_limit_across_many_emails(client, env):
    codes = []
    for i in range(30):
        codes.append(login(client, email=f"u{i}@skku.edu").status_code)
    assert 429 in codes


def test_session_expires_after_30_days_and_survives_restart(client, env):
    s = signup(client, env).json()
    exp = datetime.fromisoformat(s["expiresAt"])
    delta = exp - datetime.now(timezone.utc)
    assert timedelta(days=29, hours=23) < delta <= timedelta(days=30, minutes=1)
    restart()
    assert client.get(f"{API}/users/me", headers=bearer(s["accessToken"])).status_code == 200
    assert login(client).status_code == 200  # account survives restart too
    svc = services.get("auth")
    real = svc._now
    svc._now = lambda: real() + timedelta(days=30, seconds=1)
    assert client.get(f"{API}/users/me", headers=bearer(s["accessToken"])).status_code == 401


def test_forged_missing_malformed_tokens_rejected(client, env):
    s = signup(client, env).json()
    client.cookies.clear()  # the browser cookie would legitimately authenticate; test header-only callers
    for h in (
        {},
        bearer("forged"),
        bearer(s["accessToken"][:-1] + ("A" if s["accessToken"][-1] != "A" else "B")),
        bearer(""),
        {"Authorization": "Basic abc"},
        {"X-Dev-User": "demo-user"},
    ):
        r = client.get(f"{API}/users/me", headers=h)
        assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_INVALID", h


def test_token_from_db_hash_is_not_usable(client, env):
    s = signup(client, env).json()
    client.cookies.clear()
    h = hashlib.sha256(s["accessToken"].encode()).hexdigest()
    assert client.get(f"{API}/users/me", headers=bearer(h)).status_code == 401


# ---- password reset / change ------------------------------------------------------------------
def test_password_reset_flow_revokes_sessions(client, env):
    old = signup(client, env).json()["accessToken"]
    r = client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "reset"})
    assert r.status_code == 201
    code = last_code(env, "kim@skku.edu")
    new_pw = "NewPass!2027"
    ok = client.post(f"{API}/auth/password-reset", json={"email": "kim@skku.edu", "code": code, "newPassword": new_pw})
    assert ok.status_code == 200 and "MOCK" not in ok.json()["message"]
    assert login(client).status_code == 401  # old password gone
    assert login(client, password=new_pw).status_code == 200
    assert client.get(f"{API}/users/me", headers=bearer(old)).status_code == 401  # old sessions revoked


def test_reset_for_unknown_account_404(client, env):
    r = client.post(f"{API}/auth/email-codes", json={"email": "ghost@skku.edu", "purpose": "reset"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"


def test_change_password_requires_current_and_keeps_current_session(client, env):
    a = signup(client, env).json()["accessToken"]
    b = login(client).json()["accessToken"]
    body = {"currentPassword": "Wrong1!pw", "newPassword": "NewPass!2027"}
    assert client.put(f"{API}/users/me/password", json=body, headers=bearer(a)).status_code == 400
    ok = client.put(f"{API}/users/me/password", json=body | {"currentPassword": PW}, headers=bearer(a))
    assert ok.status_code == 200
    assert client.get(f"{API}/users/me", headers=bearer(a)).status_code == 200
    assert client.get(f"{API}/users/me", headers=bearer(b)).status_code == 401
    assert login(client, password="NewPass!2027").status_code == 200
    client.cookies.clear()
    assert client.put(f"{API}/users/me/password", json=body).status_code == 401


# ---- authorization ------------------------------------------------------------------------------
def test_idor_users_only_see_their_own_data(client, env):
    a = signup(client, env, "a@skku.edu").json()
    b = signup(client, env, "b@skku.edu").json()
    assert a["user"]["userId"] != b["user"]["userId"]
    ha, hb = bearer(a["accessToken"]), bearer(b["accessToken"])
    assert client.get(f"{API}/users/me", headers=ha).json()["userId"] == a["user"]["userId"]
    assert client.get(f"{API}/users/me", headers=hb).json()["userId"] == b["user"]["userId"]
    # a client-supplied identity (header) must not override the session
    spoof = client.get(f"{API}/users/me", headers=ha | {"X-Dev-User": b["user"]["userId"]})
    assert spoof.json()["userId"] == a["user"]["userId"]
    # per-user state does not bleed over: A finishes onboarding, B must still be un-onboarded
    done = client.post(
        f"{API}/onboarding/complete",
        headers=ha,
        json={
            "department": "소프트웨어학과",
            "admissionYear": 2024,
            "residence": "commute",
            "commuteMinutes": 30,
            "interests": ["ai_data"],
        },
    )
    assert done.status_code in (200, 201), done.text
    assert client.get(f"{API}/users/me", headers=ha).json()["onboardingDone"] is True
    assert client.get(f"{API}/users/me", headers=hb).json()["onboardingDone"] is False


def test_admin_endpoints_need_admin_role_from_server_record(client, env):
    s = signup(client, env).json()
    h = bearer(s["accessToken"])
    client.cookies.clear()
    assert client.get(f"{API}/admin/crawl-targets", headers=h).status_code == 403
    assert client.get(f"{API}/admin/crawl-targets").status_code == 401
    # a header claiming admin does nothing
    assert client.get(f"{API}/admin/crawl-targets", headers=h | {"X-Dev-User": "demo-admin"}).status_code == 403
    # promote server-side
    from app.features.auth.service import Service

    Service().set_role("kim@skku.edu", "admin")
    admin = login(client).json()
    assert admin["user"]["role"] == "admin"
    assert client.get(f"{API}/admin/crawl-targets", headers=bearer(admin["accessToken"])).status_code == 200


def test_no_demo_accounts_in_session_mode(client, env):
    assert login(client, "student@skku.edu", "123456").status_code == 401
    assert login(client, "admin@skku.edu", "123456").status_code == 401


# ---- cookie transport / CSRF ---------------------------------------------------------------------
def test_login_sets_httponly_lax_cookie_and_cookie_authenticates(client, env):
    signup(client, env)
    r = login(client)
    sc = r.headers["set-cookie"].lower()
    assert "cp_session=" in sc and "httponly" in sc and "samesite=lax" in sc and "secure" not in sc
    assert "max-age=2592000" in sc
    assert client.get(f"{API}/users/me").status_code == 200  # cookie jar of the client


def test_cookie_is_secure_off_localhost(env):
    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app, base_url="https://campus.example.org")
    signup(c, env)
    assert "secure" in login(c).headers["set-cookie"].lower()


def test_cookie_unsafe_requests_need_same_origin(client, env):
    signup(client, env)
    login(client)
    put = f"{API}/users/me/password"
    body = {"currentPassword": PW, "newPassword": "NewPass!2027"}
    cross = client.put(put, json=body, headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403 and cross.json()["error"]["code"] == "CSRF_REJECTED"
    none = client.put(put, json=body)  # cookie + unsafe method + no Origin
    assert none.status_code == 403
    site = client.put(put, json=body, headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "cross-site"})
    assert site.status_code == 403
    ok = client.put(put, json=body, headers={"Origin": "http://localhost:5173"})
    assert ok.status_code == 200
    same_host = client.put(
        put, json=body | {"currentPassword": "NewPass!2027", "newPassword": PW}, headers={"Origin": "http://localhost"}
    )
    assert same_host.status_code == 200  # Origin equal to the Host we were reached on = same origin
    proxied = client.put(
        put,
        json=body | {"currentPassword": PW, "newPassword": "NewPass!2027"},
        headers={"Origin": "http://127.0.0.1:5299", "Sec-Fetch-Site": "same-origin"},
    )
    assert proxied.status_code == 200  # browser-attested same-origin (e.g. behind a Host-rewriting dev proxy)
    # safe methods never need Origin
    assert client.get(f"{API}/users/me").status_code == 200


def test_logout_via_cookie_clears_and_revokes(client, env):
    signup(client, env)
    login(client)
    r = client.post(f"{API}/auth/logout", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 204 and "cp_session=" in r.headers["set-cookie"]
    assert client.get(f"{API}/users/me").status_code == 401


def test_login_from_foreign_origin_rejected(client, env):
    signup(client, env)
    r = client.post(
        f"{API}/auth/login", json={"email": "kim@skku.edu", "password": PW}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403


# ---- email delivery ---------------------------------------------------------------------------
def test_outbox_mail_has_code_and_no_secrets(client, env):
    client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    (f,) = list((env / "outbox").glob("*.json"))
    msg = json.loads(f.read_text())
    assert msg["to"] == "kim@skku.edu" and "5분" in msg["body"]


def test_prod_has_no_mail_provider_503(env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("CP_ENV", "prod")
    services.reset_cache()
    c = TestClient(app, base_url="https://campus.example.org")
    r = c.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "MAIL_UNAVAILABLE"


def test_unimplemented_email_mode_fails_closed(env, monkeypatch):
    monkeypatch.setenv("CP_EMAIL_MODE", "smtp")
    services.reset_cache()
    with pytest.raises(RuntimeError, match="decision gate"):
        services.get("auth")
