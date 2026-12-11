"""Opt-in OpenAI adapter (DG-4: off by default). No test reaches the network: a fake transport is injected."""

import asyncio
import json

import pytest

from app.agent.core import openai_client as oc
from app.agent.core.llm import FallbackLLM, OfflineLLM, OpenAILLM, default_llm


class FakeTransport:
    def __init__(self, reply=None, error=None):
        self.calls = []
        self.reply, self.error = reply, error

    def __call__(self, url, payload, api_key, timeout):
        self.calls.append((url, payload, api_key))
        if self.error:
            raise self.error
        return self.reply


def _responses_reply(lines):
    text = json.dumps({"lines": lines}, ensure_ascii=False)
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}


@pytest.fixture(autouse=True)
def _no_real_key(monkeypatch, tmp_path):
    monkeypatch.delenv("CP_ALLOW_PAID_LLM", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("CP_OPENAI_ENV_FILE", str(tmp_path / "absent.env"))


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")  # fakes only: every transport below is injected
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")


def test_disabled_without_the_flag_even_with_a_key(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    assert not oc.paid_enabled()
    assert isinstance(default_llm(), OfflineLLM)
    with pytest.raises(RuntimeError):
        OpenAILLM()


def test_flag_without_a_key_stays_offline(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    assert not oc.paid_enabled()
    assert isinstance(default_llm(), OfflineLLM)


def test_key_is_read_from_the_env_file(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nOTHER=1\nOPENAI_API_KEY='sk-from-file'\n", encoding="utf-8")
    monkeypatch.setenv("CP_OPENAI_ENV_FILE", str(env))
    assert oc.api_key() == "sk-from-file"


def test_generate_sends_masked_question_structured_schema_and_no_storage(enabled):
    transport = FakeTransport(_responses_reply([{"text": "장학금 신청은 12월 16일까지예요 [1].", "citations": [1]}]))
    llm = OpenAILLM(transport=transport)
    lines = asyncio.run(llm.generate("a@skku.edu 인데 장학금 마감은?", "[1] 장학금 신청은 12월 16일까지입니다."))
    assert lines == [{"text": "장학금 신청은 12월 16일까지예요 [1].", "citations": [1]}]
    url, payload, key = transport.calls[0]
    assert url.endswith("/v1/responses") and key == "sk-test-not-real"
    assert payload["store"] is False
    assert payload["text"]["format"]["type"] == "json_schema"
    assert payload["text"]["format"]["strict"] is True
    sent = json.dumps(payload, ensure_ascii=False)
    assert "a@skku.edu" not in sent and "[이메일]" in sent
    assert "12월 16일" in sent  # the cited context is what the model may use


def test_malformed_model_output_becomes_no_lines(enabled):
    llm = OpenAILLM(
        transport=FakeTransport(
            {"output": [{"type": "message", "content": [{"type": "output_text", "text": "not json"}]}]}
        )
    )
    assert asyncio.run(llm.generate("q", "[1] c")) == []


def test_fallback_uses_offline_answer_when_the_api_fails(enabled):
    llm = FallbackLLM(OpenAILLM(transport=FakeTransport(error=OSError("network down"))), OfflineLLM())
    lines = asyncio.run(llm.generate("장학금 신청", "[1] 장학금 신청은 12월 16일까지입니다."))
    assert lines and lines[0]["citations"] == [1]
    assert llm.last_error == "OpenAIError"


def test_api_errors_never_echo_the_key(enabled):
    with pytest.raises(oc.OpenAIError) as info:
        oc.OpenAIClient(transport=FakeTransport(error=OSError("boom sk-test-not-real"))).responses_json("i", "u", {})
    assert "sk-test-not-real" not in str(info.value)


def test_embeddings_are_returned_in_input_order(enabled):
    reply = {"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}]}
    embedder = oc.OpenAIEmbedder(transport=FakeTransport(reply))
    assert embedder.embed(["a", "b"]) == [[1.0, 0.0], [0.0, 1.0]]
    assert embedder.name.startswith("openai:")


def test_test_runs_never_enable_paid_calls_without_the_test_opt_in(monkeypatch):
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    assert not oc.paid_enabled()


def test_key_with_a_converted_dash_stays_offline_with_a_clear_warning(monkeypatch, caplog):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj\u2014abc")
    assert not oc.paid_enabled()
    assert "non-ASCII" in caplog.text
    assert "abc" not in caplog.text


# ---------------------------------------------------------------- NFR-PER-07 latency settings
def test_reasoning_effort_defaults_to_low_and_is_configurable(enabled, monkeypatch):
    transport = FakeTransport(_responses_reply([]))
    asyncio.run(OpenAILLM(transport=transport).generate("장학금", "[1] 자료"))
    assert transport.calls[-1][1]["reasoning"] == {"effort": "low"}
    monkeypatch.setenv("CP_OPENAI_REASONING_EFFORT", "none")
    asyncio.run(OpenAILLM(transport=transport).generate("장학금", "[1] 자료"))
    assert transport.calls[-1][1]["reasoning"] == {"effort": "none"}
    monkeypatch.setenv("CP_OPENAI_REASONING_EFFORT", "")
    asyncio.run(OpenAILLM(transport=transport).generate("장학금", "[1] 자료"))
    assert "reasoning" not in transport.calls[-1][1]


def test_instructions_ask_for_the_related_part_when_only_part_is_answerable(enabled):
    transport = FakeTransport(_responses_reply([]))
    asyncio.run(
        OpenAILLM(transport=transport).generate("기숙사 신청 방법", "[1] 기숙사 입사 신청은 12월 20일까지입니다.")
    )
    assert "일부" in transport.calls[-1][1]["instructions"]
