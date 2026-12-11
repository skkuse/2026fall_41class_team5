"""Opt-in OpenAI REST client (DG-4: off by default). No test reaches the network: a fake transport is injected.

Client-level tests from P1's closed PR #26 (the `llm.py` adapter parts depended on other #26 changes and are not here).
"""

import json
import urllib.error

import pytest

from app.agent.core import openai_client as oc

KEY = "sk-test-not-real"
SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}


class FakeTransport:
    def __init__(self, reply=None, error=None):
        self.calls = []
        self.reply, self.error = reply, error

    def __call__(self, url, payload, api_key, timeout):
        self.calls.append((url, payload, api_key, timeout))
        if self.error:
            raise self.error
        return self.reply


def _reply(text, *, reasoning=False):
    items = [{"type": "reasoning", "summary": []}] if reasoning else []
    return {"output": items + [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}


@pytest.fixture(autouse=True)
def _no_real_key(monkeypatch, tmp_path):
    monkeypatch.delenv("CP_ALLOW_PAID_LLM", raising=False)
    monkeypatch.delenv("CP_PAID_LLM_IN_TESTS", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CP_OPENAI_MODEL", raising=False)
    monkeypatch.setenv("CP_OPENAI_ENV_FILE", str(tmp_path / "absent.env"))


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")  # fakes only: every transport below is injected
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)


def test_disabled_without_the_flag_even_with_a_key(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert not oc.paid_enabled()
    with pytest.raises(RuntimeError, match="DG-4"):
        oc.OpenAIClient(transport=FakeTransport(_reply("{}")))


def test_flag_without_a_key_stays_offline(monkeypatch):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    assert not oc.paid_enabled()


def test_test_runs_never_enable_paid_calls_without_the_test_opt_in(monkeypatch):
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert not oc.paid_enabled()


def test_key_is_read_from_the_env_file(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nOTHER=1\nOPENAI_API_KEY='sk-from-file'\n", encoding="utf-8")
    monkeypatch.setenv("CP_OPENAI_ENV_FILE", str(env))
    assert oc.api_key() == "sk-from-file"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    assert oc.api_key() == "sk-from-env"  # the shell wins over the file


def test_key_with_a_converted_dash_stays_offline_with_a_clear_warning(monkeypatch, caplog):
    monkeypatch.setenv("CP_PAID_LLM_IN_TESTS", "1")
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj—abc")
    assert not oc.paid_enabled()
    assert "non-ASCII" in caplog.text
    assert "abc" not in caplog.text


def test_responses_json_sends_a_strict_schema_and_asks_not_to_store(enabled, monkeypatch):
    monkeypatch.setenv("CP_OPENAI_MODEL", "model-under-test")
    transport = FakeTransport(_reply(json.dumps({"summary": "참가자를 모집합니다."}, ensure_ascii=False)))
    out = oc.OpenAIClient(transport=transport, timeout=5).responses_json("요약하세요", "공지 본문", SCHEMA)
    assert out == {"summary": "참가자를 모집합니다."}
    url, payload, key, timeout = transport.calls[0]
    assert url == f"{oc.API_BASE}/v1/responses" and key == KEY and timeout == 5
    assert payload["model"] == "model-under-test"
    assert payload["instructions"] == "요약하세요" and payload["input"] == "공지 본문"
    assert payload["store"] is False
    assert payload["text"]["format"] == {"type": "json_schema", "name": "answer", "schema": SCHEMA, "strict": True}


def test_reasoning_items_before_the_message_are_skipped(enabled):
    transport = FakeTransport(_reply('{"summary": "ok"}', reasoning=True))
    assert oc.OpenAIClient(transport=transport).responses_json("i", "u", SCHEMA) == {"summary": "ok"}


@pytest.mark.parametrize("text", ["not json", '["a list"]', '{"summary": "cut off'])
def test_output_that_is_not_a_json_object_becomes_none(enabled, text):
    assert oc.OpenAIClient(transport=FakeTransport(_reply(text))).responses_json("i", "u", SCHEMA) is None


def test_http_errors_report_the_status_only(enabled):
    error = urllib.error.HTTPError(f"{oc.API_BASE}/v1/responses", 429, "Too Many Requests", None, None)
    with pytest.raises(oc.OpenAIError, match="^OpenAI HTTP 429$"):
        oc.OpenAIClient(transport=FakeTransport(error=error)).responses_json("i", "u", SCHEMA)


def test_api_errors_never_echo_the_key(enabled):
    with pytest.raises(oc.OpenAIError) as info:
        oc.OpenAIClient(transport=FakeTransport(error=OSError(f"boom {KEY}"))).responses_json("i", "u", SCHEMA)
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_embeddings_are_returned_in_input_order_in_batches_of_100(enabled):
    class Batches(FakeTransport):
        def __call__(self, url, payload, api_key, timeout):
            self.calls.append(payload["input"])
            rows = [{"index": i, "embedding": [float(len(t))]} for i, t in enumerate(payload["input"])]
            return {"data": list(reversed(rows))}

    transport = Batches()
    embedder = oc.OpenAIEmbedder(transport=transport)
    texts = ["x" * (i % 7 + 1) for i in range(150)]
    assert embedder.embed(texts) == [[float(len(t))] for t in texts]
    assert [len(batch) for batch in transport.calls] == [100, 50]
    assert embedder.name.startswith("openai:")


@pytest.mark.parametrize(("value", "expected"), [(None, 20.0), ("6", 6.0), ("0", 20.0), ("abc", 20.0)])
def test_request_timeout_is_configurable_for_the_stage(enabled, monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("CP_OPENAI_TIMEOUT", raising=False)
    else:
        monkeypatch.setenv("CP_OPENAI_TIMEOUT", value)
    seen = []
    client = oc.OpenAIClient(transport=lambda url, payload, key, timeout: seen.append(timeout) or {"output": []})
    client._post("/v1/responses", {})
    assert seen == [expected]
