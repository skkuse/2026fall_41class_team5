"""Routes an Ask Campus turn to a task flow, or returns None so the general agent answers.

Order: a greeting always goes to the agent (the conversation's flow stays active); then the active flow (it must
return None for anything that is not its own follow-up, e.g. "그중 제일 빨리 마감하는 건?"), then flows whose
`starts()` matches. When nobody takes the turn, the conversation has moved to a new topic and no flow stays active. Memory is per (user, chat
session), bounded (LRU) and in-process: a new conversation starts empty.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from .base import Flow, FlowContext, FlowReply


@dataclass
class _Conversation:
    active: str | None = None
    states: dict[str, dict] = field(default_factory=dict)
    shared: dict = field(default_factory=dict)


def _today():
    from app.fakes.state import today

    return today()


def is_greeting(text: str) -> bool:
    from app.agent.agents.orchestrator import _is_beta_smalltalk

    return _is_beta_smalltalk(text)


class FlowRouter:
    def __init__(self, flows: list[Flow], max_conversations: int = 500):
        self.flows = list(flows)
        self._max = max_conversations
        self._store: OrderedDict[tuple[str, str], _Conversation] = OrderedDict()
        self._lock = threading.Lock()

    def flow(self, name: str) -> Flow | None:
        return next((f for f in self.flows if f.name == name), None)

    def _conversation(self, user_id: str, session_id: str) -> _Conversation:
        key = (user_id, session_id)
        with self._lock:
            conv = self._store.get(key) or _Conversation()
            self._store[key] = conv
            self._store.move_to_end(key)
            while len(self._store) > self._max:
                self._store.popitem(last=False)
            return conv

    def active(self, user_id: str, session_id: str) -> str | None:
        with self._lock:
            conv = self._store.get((user_id, session_id))
            return conv.active if conv else None

    def handle(self, user_id: str, session_id: str, text: str) -> tuple[str, FlowReply] | None:
        text = (text or "").strip()
        if not text or is_greeting(text):
            return None
        conv = self._conversation(user_id, session_id)
        active = [f for f in self.flows if f.name == conv.active]
        # an explicit review question / review-based swap beats another flow's open state
        first = (
            [f for f in self.flows if f.name == "review_qa" and f.name != conv.active and f.claims(conv.shared, text)]
            if any(hasattr(f, "claims") for f in self.flows)
            else []
        )
        active = first + active
        order = active + [
            f
            for f in self.flows
            if f.name != conv.active
            and f not in first
            and (f.starts(text) or (hasattr(f, "continues") and f.continues(conv.shared, text)))
        ]
        today = _today()
        for flow in order:
            ctx = FlowContext(
                user_id=user_id,
                session_id=session_id,
                today=today,
                active=flow.name == conv.active,
                state=conv.states.setdefault(flow.name, {}),
                shared=conv.shared,
            )
            reply = flow.handle(ctx, text)
            if reply is not None:
                conv.active = flow.name
                reply.calls.setdefault("flow", flow.name)
                return flow.name, reply
        conv.active = None
        return None
