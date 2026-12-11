"""DG-2 MOCK auth (SDD 6.8, FR-COM-01..04,11). Demo code only; no real mail, no stored passwords."""

from datetime import timedelta

from app import services

API = "/api/v1"
CODE = "123456"


def _send(client, email="kim@skku.edu", purpose="signup"):
    return client.post(f"{API}/auth/email-codes", json={"email": email, "purpose": purpose})


def test_email_code_is_labelled_mock_and_fixed(client):
    r = _send(client)
    assert r.status_code == 201
    body = r.json()
    assert body["mock"] is True and body["mockCode"] == CODE
    assert body["resendAvailableAt"] < body["expiresAt"]


def test_rejects_non_school_domain(client):
    r = _send(client, "a@gmail.com")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_EMAIL_DOMAIN"


def test_resend_too_soon_429(client):
    assert _send(client).status_code == 201
    r = _send(client)
    assert r.status_code == 429 and r.json()["error"]["code"] == "CODE_RESEND_TOO_SOON"


def test_signup_then_login_new_user_is_not_onboarded(client):
    _send(client)
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": CODE, "password": "Abcdef1!"})
    assert r.status_code == 201
    s = r.json()
    assert s["mock"] is True and s["accessToken"].startswith("mock-")
    assert s["user"]["onboardingDone"] is False and s["user"]["role"] == "student"
    # the issued token authenticates API calls
    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {s['accessToken']}"})
    assert me.status_code == 200 and me.json()["userId"] == s["user"]["userId"]
    assert _send(client).status_code == 409  # already registered
    login = client.post(f"{API}/auth/login", json={"email": "kim@skku.edu", "password": CODE})
    assert login.status_code == 200 and login.json()["user"]["userId"] == s["user"]["userId"]


def test_duplicate_signup_email_409(client):
    _send(client)
    client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": CODE, "password": "Abcdef1!"})
    r = _send(client)
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_signup_code_mismatch_counts_down_then_invalidates(client):
    _send(client)
    body = {"email": "kim@skku.edu", "code": "000000", "password": "Abcdef1!"}
    first = client.post(f"{API}/auth/signup", json=body)
    assert first.status_code == 400 and first.json()["error"]["code"] == "CODE_MISMATCH"
    assert first.json()["error"]["remainingAttempts"] == 4
    for _ in range(4):
        last = client.post(f"{API}/auth/signup", json=body)
    assert last.json()["error"]["code"] == "CODE_EXPIRED"
    ok = client.post(f"{API}/auth/signup", json=body | {"code": CODE})
    assert ok.json()["error"]["code"] == "CODE_EXPIRED"


def test_signup_code_expires_after_5_minutes(client):
    _send(client)
    svc = services.get("auth")
    real = svc._now
    svc._now = lambda: real() + timedelta(minutes=5, seconds=1)
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": CODE, "password": "Abcdef1!"})
    assert r.json()["error"]["code"] == "CODE_EXPIRED"


def test_signup_without_code_request_is_expired(client):
    r = client.post(f"{API}/auth/signup", json={"email": "x@skku.edu", "code": CODE, "password": "Abcdef1!"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "CODE_EXPIRED"


def test_password_rule_violation_400(client):
    _send(client)
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": CODE, "password": "short"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_demo_accounts_login_and_roles(client):
    s = client.post(f"{API}/auth/login", json={"email": "student@skku.edu", "password": CODE}).json()
    assert s["user"]["userId"] == "demo-user" and s["user"]["role"] == "student"
    a = client.post(f"{API}/auth/login", json={"email": "admin@skku.edu", "password": CODE}).json()
    assert a["user"]["userId"] == "demo-admin" and a["user"]["role"] == "admin"


def test_login_failures_lock_after_five(client):
    bad = {"email": "student@skku.edu", "password": "nope"}
    for _ in range(5):
        r = client.post(f"{API}/auth/login", json=bad)
        assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"
    locked = client.post(f"{API}/auth/login", json=bad)
    assert locked.status_code == 429 and locked.json()["error"]["code"] == "LOGIN_LOCKED"
    assert "lockedUntil" in locked.json()["error"]
    even_right = client.post(f"{API}/auth/login", json={"email": "student@skku.edu", "password": CODE})
    assert even_right.status_code == 429


def test_logout_revokes_token(client):
    tok = client.post(f"{API}/auth/login", json={"email": "student@skku.edu", "password": CODE}).json()["accessToken"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get(f"{API}/users/me", headers=h).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 204
    r = client.get(f"{API}/users/me", headers=h)
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_INVALID"


def test_unknown_bearer_rejected_but_dev_header_still_works(client):
    assert client.get(f"{API}/users/me", headers={"Authorization": "Bearer forged"}).status_code == 401
    r = client.get(f"{API}/users/me", headers={"X-Dev-User": "new-abc"})
    assert r.status_code == 200 and r.json()["onboardingDone"] is False
    assert client.get(f"{API}/users/me").json()["userId"] == "demo-user"


def test_password_reset_needs_code_and_existing_account(client):
    r = _send(client, "ghost@skku.edu", "reset")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"
    assert _send(client, "student@skku.edu", "reset").status_code == 201
    ok = client.post(
        f"{API}/auth/password-reset", json={"email": "student@skku.edu", "code": CODE, "newPassword": "NewPass!2027"}
    )
    assert ok.status_code == 200 and "MOCK" in ok.json()["message"]


def test_no_email_or_password_is_retained(client):
    _send(client)
    client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": CODE, "password": "Abcdef1!"})
    dump = repr(vars(services.get("auth")))
    assert "kim@skku.edu" not in dump and "Abcdef1!" not in dump
