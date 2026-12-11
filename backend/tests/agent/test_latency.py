"""NFR-PER-07: first token <= 5 s and complete answer <= 20 s, measured per question."""

import asyncio

import pytest

from app.agent.core import latency
from app.contracts.chat import DeltaEvent, DoneEvent, StatusEvent


def fake_ask(delays):
    """An ask() whose status, first delta and done arrive after the given delays (seconds)."""

    async def ask(user_id, session_id, question):
        status, first, done = delays
        await asyncio.sleep(status)
        yield StatusEvent(stage="searching", detail="x")
        await asyncio.sleep(first)
        yield DeltaEvent(text="a")
        await asyncio.sleep(done)
        yield DoneEvent(chatId=1, status="answered")

    return ask


def test_first_token_is_the_first_delta_not_the_status_line():
    [row] = asyncio.run(latency.measure(["q"], fake_ask((0.0, 0.05, 0.05))))
    assert row.status == "answered"
    assert 40 <= row.first_token_ms < row.complete_ms
    assert row.complete_ms >= 90


def test_a_held_answer_without_text_has_no_first_token():
    async def ask(user_id, session_id, question):
        yield DoneEvent(chatId=1, status="held")

    [row] = asyncio.run(latency.measure(["q"], ask))
    assert row.first_token_ms is None and row.status == "held"


def test_summary_reports_p95_and_budget_violations():
    rows = [latency.Row(f"q{i}", "answered", 100.0 * i, 200.0 * i) for i in range(1, 21)]
    rows.append(latency.Row("slow", "answered", 6000.0, 21000.0))
    summary = latency.summarize(rows)
    assert summary.over_budget == ["slow"]
    assert summary.p95_first_token_ms >= 1900
    assert "p95" in latency.to_markdown(rows, summary)


def test_question_text_is_not_written_for_private_runs():
    rows = [latency.Row("내 학번 2021123456 장학금", "answered", 1.0, 2.0)]
    assert "2021123456" not in latency.to_markdown(rows, latency.summarize(rows))


@pytest.mark.parametrize("question", latency.DEFAULT_QUESTIONS)
def test_offline_agent_meets_the_budget(question, monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    from app.agent import ask

    [row] = asyncio.run(latency.measure([question], ask))
    assert row.first_token_ms is None or row.first_token_ms <= latency.FIRST_TOKEN_BUDGET_MS
    assert row.complete_ms <= latency.COMPLETE_BUDGET_MS
