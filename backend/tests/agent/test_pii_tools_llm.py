import asyncio

import pytest

from app.agent.core.llm import OfflineLLM, OpenAILLM
from app.agent.core.pii import PIIMasker
from app.agent.core.tools import BudgetExceeded, ToolLimitError, ToolRegistry


def test_masks_email_phone_student_id_and_name():
    masked = PIIMasker(names=["홍길동"]).mask("홍길동 홍길동@example.com 010-1234-5678 학번 20261234")
    assert "홍길동@example.com" not in masked
    assert "010-1234-5678" not in masked
    assert "20261234" not in masked
    assert "[이름]" in masked


def test_registry_enforces_per_tool_limit():
    registry = ToolRegistry(per_tool_limit=1)
    registry.register("search", lambda q: q)
    assert registry.call("search", "ok") == "ok"
    with pytest.raises(ToolLimitError):
        registry.call("search", "again")


def test_registry_fallback_is_used_for_unknown_tool():
    registry = ToolRegistry(fallback=lambda name, args, kwargs: (name, args[0]))
    assert registry.call("missing", "x") == ("missing", "x")


def test_registry_enforces_turn_budget():
    registry = ToolRegistry(turn_budget_seconds=0)
    registry.register("x", lambda: 1)
    with pytest.raises(BudgetExceeded):
        registry.call("x")


def test_offline_llm_is_deterministic_and_local():
    llm = OfflineLLM()
    first = asyncio.run(llm.generate("수강신청 일정", "수강신청은 2월 28일까지입니다."))
    second = asyncio.run(llm.generate("수강신청 일정", "수강신청은 2월 28일까지입니다."))
    assert first == second
    assert first[0]["citations"] == [1]


def test_openai_stub_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CP_ALLOW_PAID_LLM", raising=False)
    with pytest.raises(RuntimeError):
        OpenAILLM()
