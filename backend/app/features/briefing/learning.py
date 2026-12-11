"""Learned preferences for Today's Pick through the shared preference memory (P4 `preference_store`).

* Read: decayed `tag:<topic>` weights (also fed by F4 activity feedback and onboarding seeds) lift or lower notices
  on the same topics (`real_notices._interest`).
* Write: a card view or pin is stored once per (user, notice, event) in the shared event memory and teaches the
  notice's topics (FR-F3-07). Notice ids (5501.., 9001.., 7_000_000..) never collide with activity ids (101..).

`CP_BRIEFING_LEARN=0` switches both off. A failing preference store never breaks view or pin.
"""

import logging
import os
from datetime import date
from typing import Any

from app.shared import preference_store

from . import relevance

log = logging.getLogger(__name__)
_EVENTS = {"view": "open", "pin": "pin"}  # config/weights/preference.yaml events


def enabled() -> bool:
    return os.getenv("CP_BRIEFING_LEARN", "1") != "0"


def tag_weights(user_id: str, today: date) -> dict[str, float]:
    if not enabled():
        return {}
    try:
        weights = preference_store.weights(user_id, today)
    except Exception as exc:  # SQLite or Postgres (CP_DB_BACKEND) or config: ranking falls back to onboarding only
        log.warning("preference weights unavailable: %s", exc)
        return {}
    return {key.removeprefix("tag:"): w for key, w in weights.items() if key.startswith("tag:")}


def record(user_id: str, row: Any, action: str, today: date) -> None:
    if not enabled():
        return
    llm_topics = (row.get("topics") or ()) if isinstance(row, dict) else ()  # stored LLM topics (real notices)
    tags = sorted(set(relevance.topic_tags(row["title"], row["summary"] or "")) | set(llm_topics))
    try:
        preference_store.record_event(user_id, int(row["briefing_id"]), _EVENTS[action], None, tags, today)
    except Exception as exc:  # learning is best effort: the view/pin itself is already saved
        log.warning("preference event not recorded (%s): %s", action, exc)
