"""robots.txt interpretation. Only 'allowed' (explicit evidence) lets the crawler run."""

from __future__ import annotations

from urllib.robotparser import RobotFileParser

from . import USER_AGENT


def is_allowed(body: str, user_agent: str, path: str) -> bool:
    rp = RobotFileParser()
    rp.parse(body.splitlines())
    return rp.can_fetch(user_agent, path)


def verdict(status: int | None, body: str) -> str:
    """allowed | disallowed | unknown. Network failure / 5xx / odd status => unknown (never presumed)."""
    if status is None:
        return "unknown"
    if status in (404, 410):
        return "allowed"  # RFC 9309: no robots.txt means no restrictions
    if status != 200:
        return "unknown"
    return "allowed" if is_allowed(body, USER_AGENT, "/") else "disallowed"
