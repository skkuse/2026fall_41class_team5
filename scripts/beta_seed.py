#!/usr/bin/env python3
"""Populate the local CP_BETA demo with deterministic, synthetic accounts."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

KST = timezone(timedelta(hours=9))

if os.environ.get("CP_BETA") != "1":
    raise SystemExit("beta_seed refuses to run unless CP_BETA=1")
if not os.environ.get("CP_DB"):
    raise SystemExit("beta_seed requires CP_DB to point at the beta database")

BASE = os.environ.get("CP_API_URL", "http://127.0.0.1:8002").rstrip("/") + "/api/v1"
USERS = {
    "beta-a": {
        "nickname": "별빛A",
        "interests": ["coding", "music"],
        "visibility": "public",
    },
    "beta-b": {
        "nickname": "소나무B",
        "interests": ["coding", "food"],
        "visibility": "public",
    },
    "beta-c": {"nickname": "구름C", "interests": ["food"], "visibility": "private"},
    "beta-d": {"nickname": "단풍D", "interests": ["travel"], "visibility": "public"},
}


def call(method: str, path: str, user: str, body: object | None = None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    req = Request(
        BASE + path,
        data=data,
        method=method,
        headers={"X-Dev-User": user, "Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=10) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        if exc.code in (404, 409):
            return None
        raise RuntimeError(f"{method} {path}: HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"cannot reach beta API at {BASE}: {exc.reason}") from exc


def main() -> int:
    for user, profile in USERS.items():
        me = call("GET", "/users/me", user)
        if me and not me["onboardingDone"]:
            call(
                "POST",
                "/onboarding/complete",
                user,
                {
                    "department": "소프트웨어학과",
                    "admissionYear": 2024,
                    "age": 21,
                    "gender": "undisclosed",
                    "residence": "commute",
                    "commuteMinutes": 35,
                    "hobbies": ["reading"],
                    "interests": ["software"],
                    "goals": ["friends"],
                    "goalText": "합성 베타 데모",
                },
            )
        call(
            "PUT",
            "/social/profile",
            user,
            {
                "avatar": "sun",
                "exchangeOptIn": True,
                "campusId": "main",
                "buildingId": "library",
                "avatarAppearance": {
                    "hairStyle": "short",
                    "hairColor": "black",
                    "skin": "light",
                    "outfit": "hoodie",
                    "glasses": False,
                },
                **profile,
            },
        )

    # Idempotent synthetic friendship and status graph for the beta walkthrough.
    requests = call("GET", "/social/friends/requests", "beta-a") or {"outgoing": []}
    if not any(item["targetId"] == "beta-b" for item in requests["outgoing"]):
        call("POST", "/social/friends/requests", "beta-a", {"targetId": "beta-b"})
    incoming = call("GET", "/social/friends/requests", "beta-b") or {"incoming": []}
    for item in incoming["incoming"]:
        if item["requesterId"] == "beta-a":
            call(
                "POST", f"/social/friends/requests/{item['requestId']}/accept", "beta-b"
            )
    # Synthetic check-ins (place ids of the plaza map). Two share a place so the head count shows.
    # They expire after 8 hours: run the seed again before a demo.
    for user, preset, place, visibility in (
        ("beta-a", "같이 밥 먹을 사람?", "nsc-48", "friends"),
        ("beta-b", "커피 한잔해요", "nsc-71", "public"),
        ("beta-d", "운동할 사람?", "nsc-71", "public"),
    ):
        current = (call("GET", "/social/profile", user) or {}).get("status") or {}
        if not str(current.get("buildingId") or "").startswith("nsc-"):
            call(
                "POST",
                "/social/status",
                user,
                {
                    "preset": preset,
                    "campusId": "natural",
                    "buildingId": place,
                    "visibility": visibility,
                },
            )

    lounge = call("GET", "/social/lounge", "beta-a") or {"meetups": []}
    existing = {item["title"]: item for item in lounge["meetups"]}
    meetups = []
    # Relative dates: a fixed date expires and the lounge then hides the meetup (issue #6).
    soon = [(datetime.now(KST).date() + timedelta(days=n)).isoformat() for n in (1, 2)]
    for title, owner, date, tags in (
        ("합성 밥약 · 점심", "beta-a", soon[0], ["food", "coding"]),
        ("합성 밥약 · 도서관 스터디", "beta-b", soon[1], ["coding"]),
    ):
        meetup = existing.get(title)
        if meetup is None:
            meetup = call(
                "POST",
                "/social/meetups",
                owner,
                {
                    "title": title,
                    "date": date,
                    "time": "12:00",
                    "campus": "인문사회",
                    "capacity": 3,
                    "interestTags": tags,
                    "exchange": True,
                },
            )
        if meetup:
            meetups.append((meetup, owner))
    meetup = meetups[0][0] if meetups else None
    if meetup:
        applications = call(
            "POST", f"/social/meetups/{meetup['meetupId']}/applications", "beta-b"
        )
        if applications:
            call(
                "PATCH",
                f"/social/meetups/{meetup['meetupId']}/applications/{applications['applicationId']}",
                "beta-a",
                {"status": "accepted"},
            )
        cancelled = call(
            "POST", f"/social/meetups/{meetup['meetupId']}/applications", "beta-c"
        )
        if cancelled:
            call(
                "DELETE",
                f"/social/meetups/{meetup['meetupId']}/applications/{cancelled['applicationId']}",
                "beta-c",
            )
    call("POST", "/social/block/beta-d", "beta-c")
    call("POST", "/social/report/beta-d", "beta-a", {"reason": "합성 신고 시나리오"})
    for user, title in (("beta-a", "합성 개인 일정 A"), ("beta-b", "합성 개인 일정 B")):
        events = call("GET", "/events/today", user) or {"events": []}
        if not any(item["title"] == title for item in events["events"]):
            call(
                "POST",
                "/events/personal",
                user,
                {"title": title, "startAt": "2026-12-03T18:00:00+09:00"},
            )
    print(
        "Seeded synthetic beta users, profiles, meetup states, block/report, and personal events"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
