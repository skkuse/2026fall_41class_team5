from __future__ import annotations

import hashlib
import os
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

_DETAIL_KEYS = frozenset(
    {"intent", "mode", "ok", "errors", "days", "tool", "duration_ms", "provider", "reason", "attempt", "steps", "agent"}
)


def question_metadata(question: str) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(question.encode("utf-8")).hexdigest(), "length": len(question)}


@dataclass
class Trace:
    question: dict[str, Any]
    started_at: float = field(default_factory=time.monotonic)
    events: list[dict[str, Any]] = field(default_factory=list)
    verifier: str | None = None
    status: str | None = None

    def add(self, name: str, **data: Any) -> None:
        event: dict[str, Any] = {"name": name, "elapsed_ms": round((time.monotonic() - self.started_at) * 1000)}
        if name == "tool":
            event["tool"] = data.get("tool", "")
            event["args_keys"] = sorted(
                key for key in data.get("args", {}) if key.lower() not in {"token", "password", "secret", "email"}
            )
        elif name == "source":
            event["source_id"] = data.get("source_id", "")
        else:
            # Stage details (FR-AGT-10 / NFR-REL-04): short codes, numbers and flags only, never free text.
            for key in _DETAIL_KEYS & data.keys():
                value = data[key]
                if isinstance(value, bool | int | float) or (isinstance(value, str) and len(value) <= 40):
                    event[key] = value
                elif isinstance(value, list | tuple):
                    event[key] = [str(v)[:40] for v in value][:10]
        self.events.append(event)

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at


_STATUS_BY_VERIFIER = {"passed": "answered", "held": "held", "not_applicable": "out_of_scope", "rule_based": "answered"}


class TraceBuffer:
    def __init__(self, enabled: bool | None = None, max_items: int = 100):
        self.enabled = enabled if enabled is not None else os.getenv("CP_AGENT_TRACE") == "1"
        self._items: deque[dict[str, Any]] = deque(maxlen=max_items)

    def start(self, question: str, _user_id: str | int | None = None) -> Trace:
        return Trace(question_metadata(question))

    def finish(self, trace: Trace, verifier: str, status: str | None = None) -> None:
        if not self.enabled:
            return
        trace.verifier = verifier
        trace.status = status or _STATUS_BY_VERIFIER.get(verifier)
        self._items.append(
            {
                "question": trace.question,
                "events": trace.events,
                "elapsed_ms": round(trace.elapsed * 1000),
                "verifier": verifier,
                "status": trace.status,
            }
        )

    def snapshot(self) -> list[dict[str, Any]]:
        return list(self._items)


TRACE_BUFFER = TraceBuffer()
