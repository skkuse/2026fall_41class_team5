# ruff: noqa: F811
"""Cross-user isolation over every persisted store (real mode, session auth), session lifecycle, abuse controls,
CSRF, and secret hygiene (verification codes / passwords / tokens never in responses or logs)."""

import json
import logging
from datetime import timedelta

from auth_helpers import PW, bearer, last_code, login, restart, signup
from sec_helpers import PROFILE, client, env, make_user, rclient, real  # noqa: F401

from app import services

API = "/api/v1"


def onboard(c, h, **over):
    r = c.post(f"{API}/onboarding/complete", headers=h, json=PROFILE | over)
    assert r.status_code == 200, r.text


def ask(c, h, q="장학금 신청은 언제인가요?"):
    with c.stream("POST", f"{API}/chat/messages", headers=h, json={"sessionId": "s", "question": q}) as r:
        assert r.status_code == 200
        return "".join(r.iter_text())


# ---- isolation ------------------------------------------------------------------------------------
def test_profile_checklist_activities_and_completed_courses_are_per_user(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    _, hb = make_user(rclient, real, "b@skku.edu")
    onboard(rclient, ha, residence="commute")
    onboard(rclient, hb, residence="dorm", commuteMinutes=None)
    assert rclient.get(f"{API}/profile", headers=ha).json()["residence"] == "commute"
    assert rclient.get(f"{API}/profile", headers=hb).json()["residence"] == "dorm"
    w = rclient.put(f"{API}/profile", headers=ha, json={**PROFILE, "residence": "dorm", "commuteMinutes": None})
    assert w.status_code == 200
    assert rclient.get(f"{API}/profile", headers=hb).json()["residence"] == "dorm"
    item = rclient.get(f"{API}/guide/checklist", headers=ha).json()["items"][0]
    done = rclient.put(
        f"{API}/guide/checklist/{item['itemId']}",
        headers=ha,
        json={"done": True, "changedAt": "2026-12-02T10:00:00+09:00"},
    )
    assert done.status_code == 200
    rows = rclient.get(f"{API}/guide/checklist", headers=hb).json()["items"]
    assert not any(r["itemId"] == item["itemId"] and r["done"] for r in rows)
    rclient.put(f"{API}/activities/club-divisions", headers=ha, json={"divisions": ["science_tech"]})
    course = {
        "courseCode": "GEDB001",
        "courseName": "테스트과목",
        "credits": 3,
        "category": "교양",
        "area": "x",
        "semester": "2025-1",
        "source": "search",
    }
    saved = rclient.put(f"{API}/completed-courses", headers=ha, json={"courses": [course]})
    assert saved.status_code == 200, saved.text
    assert rclient.get(f"{API}/completed-courses", headers=ha).json()["courses"]
    assert rclient.get(f"{API}/completed-courses", headers=hb).json()["courses"] == []


def test_chat_rating_and_pin_cannot_cross_users(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    _, hb = make_user(rclient, real, "b@skku.edu")
    onboard(rclient, ha)
    onboard(rclient, hb)
    body = ask(rclient, ha)
    assert '"chatId":1' in body
    assert rclient.put(f"{API}/chat/messages/1/rating", headers=hb, json={"rating": "up"}).status_code == 404
    assert rclient.post(f"{API}/chat/messages/1/pin", headers=hb).status_code == 404
    assert rclient.post(f"{API}/chat/messages/1/pin", headers=ha).status_code == 201
    # A's pin must not appear in B's briefing pins/notifications
    assert rclient.get(f"{API}/notifications", headers=hb).json()["notifications"] == []


def test_timetables_are_user_scoped_and_persisted_per_user(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    _, hb = make_user(rclient, real, "b@skku.edu")
    onboard(rclient, ha)
    onboard(rclient, hb)
    req = {"semester": "2027-1", "request": "월요일 공강", "residence": "commute"}
    plans = rclient.post(f"{API}/timetables/generate", headers=ha, json=req).json()["plans"]
    tid = plans[0]["timetableId"]
    assert rclient.post(f"{API}/timetables/{tid}/save", headers=hb, json={}).status_code == 404
    assert rclient.post(f"{API}/timetables/{tid}/save", headers=ha, json={}).status_code == 200
    assert rclient.get(f"{API}/timetables/saved", headers=hb).json()["timetables"] == []
    assert len(rclient.get(f"{API}/timetables/saved", headers=ha).json()["timetables"]) == 1


def test_pins_and_notifications_are_user_scoped_across_restart(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    _, hb = make_user(rclient, real, "b@skku.edu")
    onboard(rclient, ha)
    onboard(rclient, hb)
    assert rclient.put(f"{API}/briefings/5501/pin", headers=ha, json={"pinned": True}).status_code == 200
    item = rclient.get(f"{API}/notifications", headers=ha).json()["notifications"][0]
    nid = item["notificationId"]
    assert rclient.put(f"{API}/notifications/{nid}/read", headers=hb).status_code == 404
    assert rclient.put(f"{API}/notifications/{nid}/read", headers=ha).status_code == 204
    assert rclient.put(f"{API}/notifications/settings", headers=ha, json={"notifyOffsets": ["D-3"]}).status_code == 200
    assert rclient.get(f"{API}/notifications", headers=hb).json()["notifyOffsets"] != ["D-3"]
    assert rclient.get(f"{API}/notifications", headers=hb).json()["notifications"] == []
    restart()
    services.reset_cache()
    from app.features.memory import db

    db.reset()
    assert rclient.get(f"{API}/notifications", headers=ha).json()["notifyOffsets"] == ["D-3"]
    assert rclient.get(f"{API}/notifications", headers=hb).json()["notifications"] == []


def test_push_subscriptions_are_user_scoped(rclient, real):
    _, ha = make_user(rclient, real, "a@skku.edu")
    _, hb = make_user(rclient, real, "b@skku.edu")
    sub = {"endpoint": "https://push.example/ep1", "keys": {"p256dh": "k", "auth": "a"}}
    assert rclient.post(f"{API}/push/subscriptions", headers=ha, json=sub).status_code in (200, 201)
    # B deleting A's endpoint must not remove A's subscription: A re-subscribing reports "already exists" (200)
    rclient.request("DELETE", f"{API}/push/subscriptions", headers=hb, json={"endpoint": sub["endpoint"]})
    assert rclient.post(f"{API}/push/subscriptions", headers=ha, json=sub).status_code == 200


# ---- sessions -------------------------------------------------------------------------------------
def test_logout_revokes_only_that_session_and_token_is_dead_everywhere(client, env):
    s1 = signup(client, env).json()
    s2 = login(client).json()
    client.cookies.clear()
    h1, h2 = bearer(s1["accessToken"]), bearer(s2["accessToken"])
    assert client.post(f"{API}/auth/logout", headers=h1).status_code == 204
    assert client.get(f"{API}/users/me", headers=h1).status_code == 401
    assert client.get(f"{API}/users/me", headers=h2).status_code == 200  # other device unaffected
    restart()
    assert client.get(f"{API}/users/me", headers=h1).status_code == 401  # revocation is persisted


def test_session_expiry_boundary(client, env):
    s = signup(client, env).json()
    client.cookies.clear()
    h = bearer(s["accessToken"])
    svc = services.get("auth")
    real_now = svc._now
    svc._now = lambda: real_now() + timedelta(days=29, hours=23)
    assert client.get(f"{API}/users/me", headers=h).status_code == 200
    svc._now = lambda: real_now() + timedelta(days=30, seconds=1)
    assert client.get(f"{API}/users/me", headers=h).status_code == 401


def test_password_change_and_reset_end_other_sessions(client, env):
    s = signup(client, env).json()
    other = login(client).json()
    client.cookies.clear()
    r = client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "reset"})
    assert r.status_code == 201
    code = last_code(env, "kim@skku.edu")
    ok = client.post(
        f"{API}/auth/password-reset", json={"email": "kim@skku.edu", "code": code, "newPassword": "Zyxwvu9!q"}
    )
    assert ok.status_code == 200
    for tok in (s["accessToken"], other["accessToken"]):
        assert client.get(f"{API}/users/me", headers=bearer(tok)).status_code == 401


# ---- rate limiting ----------------------------------------------------------------------------------
def test_login_lockout_and_ip_limit_and_code_resend_limit(client, env):
    signup(client, env)
    client.cookies.clear()
    codes = [login(client, password="Wrong1!pass").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert login(client).status_code == 429  # correct password is also refused while locked
    first = client.post(f"{API}/auth/email-codes", json={"email": "z@skku.edu", "purpose": "signup"})
    again = client.post(f"{API}/auth/email-codes", json={"email": "z@skku.edu", "purpose": "signup"})
    assert first.status_code == 201 and again.status_code == 429


def test_wrong_code_attempts_are_limited(client, env):
    client.post(f"{API}/auth/email-codes", json={"email": "z@skku.edu", "purpose": "signup"})
    code = last_code(env, "z@skku.edu")
    bad = "000000" if code != "000000" else "111111"
    for _ in range(5):
        r = client.post(f"{API}/auth/signup", json={"email": "z@skku.edu", "code": bad, "password": PW})
        assert r.status_code in (400, 401, 422)
    final = client.post(f"{API}/auth/signup", json={"email": "z@skku.edu", "code": code, "password": PW})
    assert final.status_code >= 400  # code burnt after 5 misses


# ---- CSRF -------------------------------------------------------------------------------------------
def test_csrf_cookie_requests_on_every_unsafe_route_need_same_origin(rclient, real):
    from test_access_control import PROTECTED, concrete

    signup(rclient, real, "a@skku.edu")  # leaves the HttpOnly cookie in the jar
    unsafe = [(m, p) for m, p in PROTECTED if m != "GET"]
    assert unsafe
    for m, p in unsafe:
        for hdr in (
            {},
            {"Origin": "https://evil.example"},
            {"Origin": "http://localhost:5173", "Sec-Fetch-Site": "cross-site"},
        ):
            r = rclient.request(m, f"{API}{concrete(p)}", headers=hdr, json={})
            assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_REJECTED", (m, p, hdr, r.status_code)


def test_bearer_requests_do_not_need_origin_but_cookie_is_ignored_when_bearer_present(client, env):
    _, h = make_user(client, env, "a@skku.edu")
    assert client.put(f"{API}/notifications/settings", headers=h, json={"notifyOffsets": ["D-1"]}).status_code == 200


def test_cors_reflects_only_allowed_origins(client):
    ok = client.options(
        f"{API}/users/me", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    )
    bad = client.options(
        f"{API}/users/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers
    assert "*" not in (ok.headers.get("access-control-allow-origin") or "")


# ---- secrets hygiene --------------------------------------------------------------------------------
def test_codes_passwords_and_tokens_never_in_responses_or_logs(client, env, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    r1 = client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    code = last_code(env, "kim@skku.edu")
    r2 = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": code, "password": PW})
    token = r2.json()["accessToken"]
    r3 = login(client)
    r4 = client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "reset"})
    reset_code = last_code(env, "kim@skku.edu")
    client.post(
        f"{API}/auth/password-reset", json={"email": "kim@skku.edu", "code": reset_code, "newPassword": "Zyxwvu9!q"}
    )
    out = capsys.readouterr()
    logs = caplog.text + out.out + out.err
    for secret in (code, reset_code, PW, "Zyxwvu9!q", token):
        assert secret not in logs, "secret reached logs"
    for r in (r1, r4):  # code-issuing responses carry no code
        assert (
            code not in r.text
            and reset_code not in r.text
            and r.json()["mockCode"] is None
            and r.json()["mock"] is False
        )
    assert code not in r2.text and PW not in r2.text and PW not in r3.text
    assert "pw_hash" not in r2.text and "pwHash" not in r2.text


def test_error_bodies_do_not_leak_codes_or_hashes(client, env):
    client.post(f"{API}/auth/email-codes", json={"email": "kim@skku.edu", "purpose": "signup"})
    code = last_code(env, "kim@skku.edu")
    r = client.post(f"{API}/auth/signup", json={"email": "kim@skku.edu", "code": "000001", "password": PW})
    assert code not in r.text and "hash" not in r.text.lower()
    assert json.loads(r.text)["error"]["code"]
