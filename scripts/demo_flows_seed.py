"""Prepare the synthetic demo accounts for the Ask Campus flows A-F (run after scripts/beta_seed.py).

Local demo server only (dev-header auth). Synthetic data only:
- beta-d: admission year 2025 + synthetic transcript (scripts/e2e/demo-transcript.json) -> flows A (timetable), F (graduation)
- beta-d and beta-a: two Friday courses in the timetable draft + synthetic calendar (scripts/e2e/demo-1211.ics)
  -> flow D (today). beta-d alone can then run every flow A-F (one account on stage, no switching).
- all beta accounts: no pinned home cards, so the pin in flow B starts clean
- beta-d: Ask Campus history cleared, then one earlier conversation ("오늘 일정 알려줘", rules-only flow, no LLM) so
  "이전 대화 복원" can be shown first
- 공강 광장: two synthetic hosts (demo-host-1/2) open three synthetic meetups on 자연과학캠퍼스 for 2026-12-11/14
  (one after beta-d's Friday classes, one during them, one same-class study). beta-d's own open meetups are cancelled
  so "소공개 시험 스터디 열고 싶어" starts clean. Re-running does not add duplicates.
Usage: CP_API_URL=http://127.0.0.1:8000 backend/.venv/bin/python scripts/demo_flows_seed.py
"""

import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

API = os.environ.get("CP_API_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
E2E = Path(__file__).resolve().parent / "e2e"
DRAFT = (
    ("8022512", "SWE3002"),
    ("8021782", "SWE3011"),
)  # Fri 15:00 / Fri 12:00 in the 2026-2 catalog
PROFILE_KEYS = ("department", "admissionYear", "age", "gender", "residence", "commuteMinutes", "hobbies",
                "interests", "goals", "goalText", "notifyOffsets")  # fmt: skip


def call(
    method: str,
    path: str,
    user: str,
    body=None,
    raw: bytes | None = None,
    ctype="application/json",
):
    data = (
        raw
        if raw is not None
        else (json.dumps(body).encode() if body is not None else None)
    )
    req = urllib.request.Request(
        API + path, data=data, method=method, headers={"X-Dev-User": user}
    )
    if data is not None:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            text = res.read().decode()
            return json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        return {"error": e.code}


def seed_transcript() -> str:
    profile = call("GET", "/profile", "beta-d")
    if "error" in profile:
        return f"beta-d profile unavailable ({profile['error']}): run scripts/beta_seed.py first"
    profile["admissionYear"] = 2025
    call(
        "PUT",
        "/profile",
        "beta-d",
        {k: profile.get(k) for k in PROFILE_KEYS if k in profile},
    )
    courses = json.loads((E2E / "demo-transcript.json").read_text(encoding="utf-8"))[
        "courses"
    ]
    call("PUT", "/completed-courses", "beta-d", {"courses": courses})
    saved = call("GET", "/completed-courses", "beta-d")
    return f"beta-d: year 2025, {len(saved.get('courses', []))} synthetic courses"


def seed_today(user: str) -> str:
    have = {
        c["id"] for c in call("GET", "/timetables/beta/draft", user).get("items", [])
    }
    added = []
    for course_id, code in DRAFT:
        if course_id in have:
            added.append(code)
            continue
        found = call("GET", f"/timetables/beta/courses/by-id?ids={course_id}", user)
        if not found or not (found.get("items") if isinstance(found, dict) else found):
            continue  # catalog without this section (no private catalog): flow D still works from the calendar
        if "error" not in (
            call("POST", f"/timetables/beta/draft/{course_id}", user) or {}
        ):
            added.append(code)
    boundary = uuid.uuid4().hex
    ics = (E2E / "demo-1211.ics").read_bytes()
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="demo-1211.ics"\r\n'
        f"Content-Type: text/calendar\r\n\r\n".encode()
        + ics
        + f"\r\n--{boundary}--\r\n".encode()
    )
    result = call(
        "POST",
        "/events/import/ics",
        user,
        raw=body,
        ctype=f"multipart/form-data; boundary={boundary}",
    )
    return f"{user}: draft {added or 'none (no catalog)'}, calendar imported {result.get('imported', result)}"


def unpin_all() -> str:
    count = 0
    for user in ("beta-a", "beta-b", "beta-c", "beta-d"):
        today = call("GET", "/briefings/today", user) or {}
        for card in today.get("briefings", []):
            if card.get("isPinned"):
                call(
                    "PUT",
                    f"/briefings/{card['briefingId']}/pin",
                    user,
                    {"pinned": False},
                )
                count += 1
    return f"unpinned {count} cards"


PREVIOUS_QUESTION = "오늘 일정 알려줘"


def reset_history(user: str) -> str:
    """Delete the account's saved conversations, then ask one question so a previous conversation exists."""
    removed = 0
    for _ in range(100):  # the list is paged at 50
        listed = call("GET", "/chat/sessions", user) or {}
        if "sessions" not in listed:
            return f"{user}: history API unavailable ({listed.get('error')})"
        if not listed["sessions"]:
            break
        for item in listed["sessions"]:
            call("DELETE", f"/chat/sessions/{item['sessionId']}", user)
            removed += 1
    req = urllib.request.Request(
        API + "/chat/messages",
        data=json.dumps(
            {"sessionId": str(uuid.uuid4()), "question": PREVIOUS_QUESTION}
        ).encode(),
        method="POST",
        headers={"X-Dev-User": user, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        done = "event: done" in res.read().decode()
    return f"{user}: history cleared ({removed}), previous conversation {'ready' if done else 'FAILED'}"


MEETUPS = (
    ("demo-host-1", {"title": "합성 · 학술정보관 보드게임", "date": "2026-12-11", "time": "17:30", "campus": "자연과학",
                     "capacity": 4, "kind": "hangout", "durationMinutes": 60, "place": "삼성학술정보관 1층"}),
    ("demo-host-2", {"title": "합성 · 점심 밥약", "date": "2026-12-11", "time": "12:30", "campus": "자연과학",
                     "capacity": 3, "kind": "meal", "durationMinutes": 60, "place": "학생회관 식당"}),
    ("demo-host-2", {"title": "합성 · 소공개 기말 스터디", "date": "2026-12-14", "time": "18:00", "campus": "자연과학",
                     "capacity": 4, "kind": "study", "durationMinutes": 90, "place": "제2공학관",
                     "courseCode": "SWE3002", "courseName": "소프트웨어공학개론"}),
)  # fmt: skip


def seed_meetups() -> str:
    """Synthetic 공강 meetups for the plaza demo; idempotent by title."""
    for host in sorted({h for h, _ in MEETUPS}):
        call("PUT", "/social/profile", host, {"nickname": f"합성 {host[-1]}", "visibility": "public"})
    for item in (call("GET", "/social/meetups/mine", "beta-d") or {}).get("meetups", []):
        if item["status"] == "open":
            call("POST", f"/social/meetups/{item['meetupId']}/cancel", "beta-d")
    made = 0
    for host, body in MEETUPS:
        have = {m["title"] for m in (call("GET", "/social/meetups/mine", host) or {}).get("meetups", []) if m["status"] == "open"}
        if body["title"] not in have:
            made += "meetupId" in (call("POST", "/social/meetups", host, body) or {})
    return f"plaza: {made} synthetic meetups added ({len(MEETUPS)} expected in total)"


def main() -> int:
    if (call("GET", "/health", "beta-a") or {}).get("authentication") != "dev-header":
        print(
            "refusing: the server is not a local dev-header demo server",
            file=sys.stderr,
        )
        return 1
    for line in (
        seed_transcript(),
        seed_today("beta-d"),
        seed_today("beta-a"),
        unpin_all(),
        reset_history("beta-d"),
        seed_meetups(),
    ):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
