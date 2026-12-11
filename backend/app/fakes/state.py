"""In-memory state shared by all Fakes. Process-local, resets on restart. NOT a real store."""

import os
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def now_iso() -> str:
    return datetime.now(KST).replace(microsecond=0).isoformat()


def today() -> date:
    frozen = os.getenv("CP_FAKE_TODAY")
    if frozen:
        return date.fromisoformat(frozen)
    return datetime.now(KST).date()


def day_offset(days: int) -> str:
    return (today() + timedelta(days=days)).isoformat()


@dataclass
class UserState:
    onboarding_done: bool = True
    draft: dict | None = None
    profile: dict = field(default_factory=dict)
    completed: list[dict] = field(default_factory=list)
    pinned: set[int] = field(default_factory=set)
    extra_briefings: list[dict] = field(default_factory=list)
    viewed: set[int] = field(default_factory=set)
    checklist: dict[int, bool] = field(default_factory=dict)
    checklist_changed_at: dict[int, str] = field(default_factory=dict)
    feedback: dict[int, str] = field(default_factory=dict)
    divisions: list[str] = field(default_factory=list)
    saved_timetables: list[dict] = field(default_factory=list)
    chats: dict[int, dict] = field(default_factory=dict)


DEFAULT_PROFILE = {
    "department": "소프트웨어학과",
    "admissionYear": 2026,
    "studentType": "freshman",
    "residence": None,
    "commuteMinutes": None,
    "hobbies": [],
    "interests": ["ai_data"],
    "goals": [],
    "clubDivisions": [],
    "notifyOffsets": ["D-3", "D-1"],
}

_users: dict[str, UserState] = {}
_chat_seq = [0]
_briefing_seq = [9000]


def get(user_id: str) -> UserState:
    if user_id not in _users:
        state = UserState(onboarding_done=not user_id.startswith("new-"))
        state.profile = deepcopy(DEFAULT_PROFILE) | {"updatedAt": now_iso()}
        _users[user_id] = state
    return _users[user_id]


def reset(user_id: str | None = None) -> None:
    if user_id is None:
        _users.clear()
        _chat_seq[0], _briefing_seq[0] = 0, 9000
    else:
        _users.pop(user_id, None)


def next_chat_id() -> int:
    _chat_seq[0] += 1
    return _chat_seq[0]


def next_briefing_id() -> int:
    _briefing_seq[0] += 1
    return _briefing_seq[0]
