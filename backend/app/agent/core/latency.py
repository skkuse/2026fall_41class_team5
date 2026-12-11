"""NFR-PER-07 latency measurement: first answer token <= 5 s, complete answer <= 20 s.

    cd backend && .venv/bin/python -m app.agent.core.latency            # offline (default)
    CP_ALLOW_PAID_LLM=1 .venv/bin/python -m app.agent.core.latency      # with the OpenAI adapter (paid)

"First token" is the first DeltaEvent (answer text), not the status line. Questions are printed through
the PII masker, so a private run never writes a student number or e-mail into the report.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import time
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field

from app.contracts import chat as C

from .pii import PIIMasker

FIRST_TOKEN_BUDGET_MS = 5_000
COMPLETE_BUDGET_MS = 20_000

DEFAULT_QUESTIONS = (
    "수강신청 일정 알려줘",
    "국가장학금 신청 방법은?",
    "졸업요건이 궁금해요",
    "기숙사 신청 방법",
    "이번 주에 뭐 해야 해?",
    "인공지능 수업 추천해줘",
    "휴학 신청은 어떻게 해?",
    "오늘 날씨 알려줘",
)

AskFn = Callable[[str, str, str], AsyncIterator[C.ChatEvent]]


@dataclass(frozen=True)
class Row:
    question: str
    status: str
    first_token_ms: float | None
    complete_ms: float


@dataclass(frozen=True)
class Summary:
    count: int
    p95_first_token_ms: float | None
    p95_complete_ms: float
    over_budget: list[str] = field(default_factory=list)


async def measure(questions: Sequence[str], ask: AskFn, user_id: str = "latency-probe") -> list[Row]:
    rows: list[Row] = []
    for index, question in enumerate(questions):
        started = time.perf_counter()
        first: float | None = None
        status = "error"
        async for event in ask(user_id, f"latency-{index}", question):
            elapsed = (time.perf_counter() - started) * 1000
            if isinstance(event, C.DeltaEvent) and first is None:
                first = elapsed
            elif isinstance(event, C.DoneEvent):
                status = event.status
            elif isinstance(event, C.ErrorEvent):
                status = f"error:{event.code}"
        rows.append(Row(question, status, first, (time.perf_counter() - started) * 1000))
    return rows


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def summarize(rows: Sequence[Row]) -> Summary:
    firsts = [r.first_token_ms for r in rows if r.first_token_ms is not None]
    over = [
        r.question
        for r in rows
        if r.complete_ms > COMPLETE_BUDGET_MS
        or (r.first_token_ms is not None and r.first_token_ms > FIRST_TOKEN_BUDGET_MS)
    ]
    return Summary(len(rows), _p95(firsts) if firsts else None, _p95([r.complete_ms for r in rows]), over)


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value:,.0f}"


def to_markdown(rows: Sequence[Row], summary: Summary) -> str:
    mask = PIIMasker().mask
    lines = ["| 질문 | 결과 | 첫 글자 ms | 완료 ms |", "| --- | --- | ---: | ---: |"]
    lines += [f"| {mask(r.question)} | {r.status} | {_ms(r.first_token_ms)} | {_ms(r.complete_ms)} |" for r in rows]
    lines += [
        "",
        f"- {summary.count}개 질문, p95 첫 글자 {_ms(summary.p95_first_token_ms)} ms"
        f" (기준 {FIRST_TOKEN_BUDGET_MS:,}), p95 완료 {_ms(summary.p95_complete_ms)} ms (기준 {COMPLETE_BUDGET_MS:,})",
        f"- 기준 초과: {', '.join(mask(q) for q in summary.over_budget) or '없음'}",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("questions", nargs="*", help="questions to time (default: the demo set)")
    args = parser.parse_args(argv)
    from app.agent import ask

    rows = asyncio.run(measure(args.questions or DEFAULT_QUESTIONS, ask))
    summary = summarize(rows)
    print(to_markdown(rows, summary))
    return 1 if summary.over_budget else 0


if __name__ == "__main__":
    raise SystemExit(main())
