"""The only way a flow talks to the class LLM: JSON in, JSON out, and only interpretation or wording.

Off unless paid calls are allowed (DG-4: CP_ALLOW_PAID_LLM=1 + OPENAI_API_KEY). Callers must pass no name,
student id, email or token, and must check every returned value against their own data before using it.
"""

from __future__ import annotations

import json

from app.features.timetable import llm as _client

LLM_OFF, LLM_USED, LLM_FAILED = "off", "used", "failed"


def available() -> bool:
    return _client.available()


def ask_json(system: str, payload: dict) -> tuple[dict | None, str]:
    """(result or None, mode). mode is "off" (no paid calls), "used" or "failed" (call or JSON failed)."""
    if not _client.available():
        return None, LLM_OFF
    try:
        raw = _client.chat_json(system, json.dumps(payload, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - a failed call must never break the answer
        return None, LLM_FAILED
    return (raw, LLM_USED) if isinstance(raw, dict) else (None, LLM_FAILED)
