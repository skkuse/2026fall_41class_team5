"""Ask Campus task flows: shared types.

A flow answers one kind of student request (timetable, today, notice, scholarship, club, graduation) from tools
and data. The router (`router.py`) calls flows before the general agent. A flow:
- returns None when the turn is not its business (the agent answers instead) and then changes nothing;
- asks only for values its tool cannot run without (1-2 at a time), reusing the profile and `ctx.state`;
- reads every fact (dates, deadlines, credits, eligibility, sections) from code and data, never from the LLM;
  the LLM (`flows.llm`) may only interpret the question and word the explanation;
- writes the answer as "one-line conclusion -> key facts -> next action / sources" in the chat Markdown subset:
  paragraphs, `- ` lists, `**bold**`, `[n]` citations (n = 1-based index into `sources`) and `| a | b |` tables;
- never stores, pins or saves anything the student did not ask for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Protocol

Status = Literal["ask", "answered", "held"]


@dataclass
class FlowReply:
    text: str
    status: Status  # "ask" = the flow needs a value (shown as a normal answer); "held" = cannot answer (data missing)
    sources: list[tuple[str, str]] = field(default_factory=list)  # (title, url); [n] in text points here
    deadline: str | None = None  # ISO date of a verified deadline the student may pin (else None)
    calls: dict = field(default_factory=dict)  # sanitized trace: {"llm": "used|off|failed|none", "tools": [...]}


@dataclass
class FlowContext:
    user_id: str
    session_id: str
    today: date  # KST demo clock (app.fakes.state.today)
    active: bool  # this flow answered the previous turn of this conversation
    state: dict  # this flow's memory for this conversation (mutable; empty in a new conversation)
    shared: dict  # conversation memory shared by all flows (e.g. graduation -> timetable hand-off)


class Flow(Protocol):
    name: str

    def starts(self, text: str) -> bool:
        """Is this an explicit new request for this flow (e.g. "나한테 맞는 장학금 있어?")?"""
        ...

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        """Called when `starts(text)` or when `ctx.active` (a possible follow-up). None = not mine."""
        ...
