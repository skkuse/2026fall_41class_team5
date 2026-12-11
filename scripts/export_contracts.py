"""Regenerate contracts/openapi.json and contracts/examples/* from the Fakes.

Run from repo root:  backend/.venv/bin/python scripts/export_contracts.py [--check]
--check fails (exit 1) if committed files differ from regenerated ones (CI drift guard).
Only P1 commits changes to contracts/ (see docs/CONTRACT_CHANGES.md).
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["CP_MODE"] = "fake"
os.environ["CP_ENV"] = "dev"
os.environ["CP_AUTH_MODE"] = "dev-header"  # examples are recorded with the dev header
os.environ["CP_FAKE_TODAY"] = (
    "2026-12-03"  # keep date-relative fake examples stable across day rollovers
)

from fastapi.testclient import TestClient  # noqa: E402

from app.fakes import state  # noqa: E402
from app.main import app  # noqa: E402

CONTRACTS = ROOT / "contracts"
API = "/api/v1"
NEW = {"X-Dev-User": "new-example"}
ADMIN = {"X-Dev-User": "demo-admin"}
RULE = {
    "department": "소프트웨어학과",
    "admissionYear": 2027,
    "totalCredits": 128,
    "categoryCredits": {"전공핵심": 30, "전공심화": 42, "교양": 36},
    "requiredCourses": ["SWE2001", "SWE2015"],
    "recommendedCourses": {"1-1": ["GEDT001"]},
    "sourceUrl": "https://www.skku.edu/skku/edu/bachelor/graduation.do",
}

# (example name, user header, method, path, json body)  -- order matters (state carries over)
CASES = [
    ("health", None, "GET", "/health", None),
    ("me_onboarded", None, "GET", "/users/me", None),
    ("departments", None, "GET", "/departments", None),
    ("onboarding_blocked_briefing", NEW, "GET", "/briefings/today", None),
    (
        "onboarding_draft_put",
        NEW,
        "PUT",
        "/onboarding/draft",
        {
            "step": 2,
            "answers": {
                "department": "소프트웨어학과",
                "admissionYear": 2026,
                "residence": "dorm",
            },
        },
    ),
    (
        "onboarding_complete",
        NEW,
        "POST",
        "/onboarding/complete",
        {
            "department": "소프트웨어학과",
            "admissionYear": 2026,
            "residence": "commute",
            "commuteMinutes": 40,
            "hobbies": ["reading"],
            "interests": ["ai_data"],
            "goals": ["club"],
            "goalText": "학회 활동",
        },
    ),
    (
        "onboarding_complete_invalid",
        NEW,
        "POST",
        "/onboarding/complete",
        {
            "department": "소프트웨어학과",
            "admissionYear": 1999,
            "residence": "dorm",
            "interests": [],
        },
    ),
    ("profile", None, "GET", "/profile", None),
    ("briefings_today", None, "GET", "/briefings/today", None),
    ("briefing_pin", None, "PUT", "/briefings/5501/pin", {"pinned": True}),
    ("briefing_pin_not_found", None, "PUT", "/briefings/1/pin", {"pinned": True}),
    ("guide_categories", None, "GET", "/guide/categories", None),
    ("guide_cards", None, "GET", "/guide/cards", None),
    ("guide_card_detail", None, "GET", "/guide/cards/1", None),
    ("guide_checklist", None, "GET", "/guide/checklist", None),
    (
        "guide_checklist_update",
        None,
        "PUT",
        "/guide/checklist/7",
        {"done": True, "changedAt": "2026-12-02T10:00:00+09:00"},
    ),
    (
        "guide_checklist_update_stale",
        None,
        "PUT",
        "/guide/checklist/7",
        {"done": False, "changedAt": "2026-12-01T10:00:00+09:00"},
    ),
    (
        "activities_needs_divisions",
        None,
        "GET",
        "/activities/recommendations?category=all",
        None,
    ),
    (
        "activities_divisions_put",
        None,
        "PUT",
        "/activities/club-divisions",
        {"divisions": ["science_tech"]},
    ),
    (
        "activities_recommendations",
        None,
        "GET",
        "/activities/recommendations?category=all",
        None,
    ),
    ("activity_feedback", None, "POST", "/activities/88/feedback", {"type": "save"}),
    ("activity_detail", None, "GET", "/activities/88", None),
    ("activity_history", None, "GET", "/activities/history", None),
    (
        "timetable_generate",
        None,
        "POST",
        "/timetables/generate",
        {
            "semester": "2027-1",
            "request": "AI 수업 듣고 싶고, 금요일은 공강",
            "residence": "commute",
        },
    ),
    (
        "timetable_infeasible",
        None,
        "POST",
        "/timetables/generate",
        {
            "semester": "2027-1",
            "conditions": {"freeDays": ["MON", "TUE", "WED", "THU", "FRI"]},
        },
    ),
    ("timetable_save", None, "POST", "/timetables/7001/save", {}),
    ("timetable_save_exists", None, "POST", "/timetables/7002/save", {}),
    ("timetable_saved", None, "GET", "/timetables/saved", None),
    # DG-2 MOCK: auth / notifications / push / admin (demo data only)
    (
        "auth_email_code",
        None,
        "POST",
        "/auth/email-codes",
        {"email": "example@skku.edu", "purpose": "signup"},
    ),
    (
        "auth_email_code_bad_domain",
        None,
        "POST",
        "/auth/email-codes",
        {"email": "a@example.com", "purpose": "signup"},
    ),
    (
        "auth_signup_code_mismatch",
        None,
        "POST",
        "/auth/signup",
        {"email": "example@skku.edu", "code": "000000", "password": "Demo!2027ab"},
    ),
    (
        "auth_signup",
        None,
        "POST",
        "/auth/signup",
        {"email": "example@skku.edu", "code": "123456", "password": "Demo!2027ab"},
    ),
    (
        "auth_login",
        None,
        "POST",
        "/auth/login",
        {"email": "admin@skku.edu", "password": "123456"},
    ),
    (
        "auth_login_invalid",
        None,
        "POST",
        "/auth/login",
        {"email": "student@skku.edu", "password": "wrong"},
    ),
    (
        "auth_password_reset_code",
        None,
        "POST",
        "/auth/email-codes",
        {"email": "student@skku.edu", "purpose": "reset"},
    ),
    (
        "auth_password_reset",
        None,
        "POST",
        "/auth/password-reset",
        {"email": "student@skku.edu", "code": "123456", "newPassword": "NewPass!2027"},
    ),
    ("notifications_list", None, "GET", "/notifications", None),
    ("notification_read", None, "PUT", "/notifications/550103/read", None),
    (
        "notification_settings",
        None,
        "PUT",
        "/notifications/settings",
        {"notifyOffsets": ["D-3", "D-1"]},
    ),
    ("push_vapid_key", None, "GET", "/push/vapid-public-key", None),
    (
        "push_subscribe",
        None,
        "POST",
        "/push/subscriptions",
        {
            "endpoint": "https://push.example.test/abc",
            "keys": {"p256dh": "MOCK-p256dh", "auth": "MOCK-auth"},
        },
    ),
    (
        "push_unsubscribe",
        None,
        "DELETE",
        "/push/subscriptions",
        {"endpoint": "https://push.example.test/abc"},
    ),
    ("admin_forbidden", None, "GET", "/admin/crawl-targets", None),
    ("admin_crawl_targets", ADMIN, "GET", "/admin/crawl-targets", None),
    (
        "admin_crawl_target_add",
        ADMIN,
        "POST",
        "/admin/crawl-targets",
        {
            "name": "장학 공지 게시판",
            "url": "https://www.skku.edu/skku/campus/support/scholarship.do",
            "type": "notice_board",
            "interval": "6h",
        },
    ),
    ("admin_crawl_run", ADMIN, "POST", "/admin/crawl-runs", {"targetId": 1}),
    ("admin_review_cases", ADMIN, "GET", "/admin/review-cases?status=pending", None),
    (
        "admin_review_save",
        ADMIN,
        "PUT",
        "/admin/review-cases/41",
        {
            "result": "add_knowledge",
            "note": "출처 보강",
            "addedSources": ["https://demo.skku.edu/notice/5501"],
        },
    ),
    (
        "admin_review_unreachable",
        ADMIN,
        "PUT",
        "/admin/review-cases/42",
        {"result": "add_knowledge", "addedSources": ["http://dead.invalid/x"]},
    ),
    ("admin_activities", ADMIN, "GET", "/admin/activities", None),
    (
        "admin_activity_create",
        ADMIN,
        "POST",
        "/admin/activities",
        {
            "name": "교내 해커톤",
            "category": "external",
            "description": "48시간 동안 …",
            "tags": ["개발", "창업"],
            "recruitStart": "2027-03-10",
            "recruitEnd": "2027-04-01",
        },
    ),
    (
        "admin_graduation_rule",
        ADMIN,
        "GET",
        "/admin/graduation-rules?department=소프트웨어학과&admissionYear=2027",
        None,
    ),
    ("admin_graduation_rule_save", ADMIN, "PUT", "/admin/graduation-rules", RULE),
    (
        "admin_graduation_rule_invalid",
        ADMIN,
        "PUT",
        "/admin/graduation-rules",
        RULE | {"totalCredits": -1, "requiredCourses": ["bad code"]},
    ),
    (
        "validation_error",
        None,
        "POST",
        "/chat/messages",
        {"sessionId": "s", "question": ""},
    ),
]
CHAT_CASES = [
    ("chat_answered", "수강신청 어떻게 해?"),
    ("chat_scholarship_deadline", "장학금 신청은 어떻게 해?"),
    ("chat_held", "보류 테스트"),
    ("chat_out_of_scope", "날씨 어때?"),
    ("chat_reset", "리셋 테스트"),
    ("chat_error", "오류 테스트"),
]


def build() -> dict[str, str]:
    state.reset()
    out: dict[str, str] = {}
    client = TestClient(app)
    out["openapi.json"] = (
        json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    for name, headers, method, path, body in CASES:
        resp = client.request(method, API + path, json=body, headers=headers or {})
        payload = {
            "request": {"method": method, "path": API + path, "body": body},
            "status": resp.status_code,
            "response": resp.json() if resp.content else None,
        }
        out[f"examples/{name}.json"] = (
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        )
    for name, question in CHAT_CASES:
        with client.stream(
            "POST",
            f"{API}/chat/messages",
            json={"sessionId": "example", "question": question},
        ) as resp:
            text = "".join(resp.iter_text())
        out[f"examples/{name}.sse.txt"] = text
    state.reset()
    return out


def normalize(text: str) -> str:
    """Drop time-dependent values so --check is stable across days."""
    import re

    text = re.sub(r"mock-[A-Za-z0-9_-]{10,}", "mock-<token>", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+09:00", "<ts>", text)
    return re.sub(
        r'"(deadline|briefDate|recruitStart|recruitEnd|at)": "\d{4}-\d{2}-\d{2}"',
        r'"\1": "<date>"',
        text,
    )


def main() -> int:
    files = build()
    if "--check" in sys.argv:
        bad = [
            n
            for n, t in files.items()
            if not (CONTRACTS / n).exists()
            or normalize((CONTRACTS / n).read_text(encoding="utf-8")) != normalize(t)
        ]
        if bad:
            print("CONTRACT DRIFT:", *bad, sep="\n  ")
            print(
                "Run: backend/.venv/bin/python scripts/export_contracts.py  (P1 only)"
            )
            return 1
        print(f"contracts OK ({len(files)} files)")
        return 0
    (CONTRACTS / "examples").mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (CONTRACTS / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(files)} files to contracts/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
