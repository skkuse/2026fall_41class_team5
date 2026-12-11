"""Record robots.txt results (status + evidence + date) into the source registry. No network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from tools.crawl import USER_AGENT, robots

VALID = {"unchecked", "allowed", "disallowed", "unknown"}  # 'allowed-presumed' is deliberately not a value


def apply_robots(registry: dict, host: str, http_status: int | None, body: str, checked_at: str, note: str = "") -> int:
    """Set robots_status+evidence for every source on host; returns how many sources changed."""
    base = robots.verdict(http_status, body)
    changed = 0
    for src in registry["sources"]:
        parts = urlsplit(src["url"])
        if parts.netloc != host:
            continue
        status = base
        if status == "allowed" and http_status == 200 and not robots.is_allowed(body, USER_AGENT, parts.path or "/"):
            status = "disallowed"
        src["robots_status"] = status
        src["robots_evidence"] = {
            "checked_at": checked_at,
            "robots_url": f"{parts.scheme}://{host}/robots.txt",
            "http_status": http_status,
            "user_agent": USER_AGENT,
            "sha256": hashlib.sha256(body.encode()).hexdigest() if http_status == 200 else None,
            "robots_txt": body if http_status == 200 and len(body) <= 4096 else None,
            "note": note,
        }
        changed += 1
    return changed


def save(path: Path, registry: dict) -> None:
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
