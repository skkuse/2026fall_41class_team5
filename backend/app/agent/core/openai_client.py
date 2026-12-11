"""Opt-in OpenAI REST client (DG-4: paid calls stay off unless CP_ALLOW_PAID_LLM=1 is set explicitly).

Standard library only (no SDK dependency). The key comes from OPENAI_API_KEY or the git-ignored
backend/.env; it is never logged and never included in error messages. Responses are not stored
(`store: false`). Callers mask PII before sending.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

API_BASE = "https://api.openai.com"
DEFAULT_CHAT_MODEL = "gpt-6.2-astra"
DEFAULT_EMBED_MODEL = "text-embedding-3-small"
_BACKEND = Path(__file__).resolve().parents[3]
_log = logging.getLogger(__name__)

Transport = Callable[[str, dict, str, float], dict]


class OpenAIError(RuntimeError):
    """A failed API call; the message names the failure kind only, never the key or the payload."""


def _env_file() -> Path:
    return Path(os.getenv("CP_OPENAI_ENV_FILE") or _BACKEND / ".env")


def api_key() -> str | None:
    if os.getenv("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"].strip()
    try:
        lines = _env_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        name, sep, value = line.strip().partition("=")
        if sep and name.strip() == "OPENAI_API_KEY":
            return value.strip().strip("'\"") or None
    return None


def paid_enabled() -> bool:
    """Both an explicit opt-in flag and a key are required. Test runs never call the paid API
    unless a test opts in with fakes (CP_PAID_LLM_IN_TESTS=1)."""
    if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("CP_PAID_LLM_IN_TESTS") != "1":
        return False
    if os.getenv("CP_ALLOW_PAID_LLM") != "1":
        return False
    key = api_key()
    if key and not key.isascii():
        # Typical cause: "--" turned into an em dash while copying the key through a messenger.
        _log.warning("OPENAI_API_KEY has non-ASCII characters (e.g. a dash converted to '—'); staying offline")
        return False
    return bool(key)


def chat_model() -> str:
    return os.getenv("CP_OPENAI_MODEL") or DEFAULT_CHAT_MODEL


def reasoning_effort() -> str | None:
    """NFR-PER-07: answers are short extractions, so reasoning is kept low by default ("" sends no setting)."""
    value = os.getenv("CP_OPENAI_REASONING_EFFORT", "low").strip()
    return value or None


def embed_model() -> str:
    return os.getenv("CP_OPENAI_EMBED_MODEL") or DEFAULT_EMBED_MODEL


def urllib_transport(url: str, payload: dict, key: str, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https host
        return json.loads(response.read().decode("utf-8"))


def request_timeout() -> float:
    """Seconds per OpenAI call (`CP_OPENAI_TIMEOUT`, default 20). On stage a short value lets the offline
    extractive answer take over quickly when the API is slow (NFR-AVL-02, NFR-PER-07)."""
    try:
        value = float(os.getenv("CP_OPENAI_TIMEOUT", "20"))
    except ValueError:
        return 20.0
    return value if value > 0 else 20.0


class OpenAIClient:
    def __init__(self, transport: Transport | None = None, timeout: float | None = None):
        if not paid_enabled():
            raise RuntimeError("paid LLM disabled; set CP_ALLOW_PAID_LLM=1 and OPENAI_API_KEY (DG-4)")
        self._key = api_key() or ""
        self._transport = transport or urllib_transport
        self.timeout = timeout if timeout is not None else request_timeout()

    def _post(self, path: str, payload: dict) -> dict:
        try:
            return self._transport(f"{API_BASE}{path}", payload, self._key, self.timeout)
        except urllib.error.HTTPError as exc:
            raise OpenAIError(f"OpenAI HTTP {exc.code}") from None
        except Exception as exc:  # network, timeout, bad JSON: report the kind only
            raise OpenAIError(f"OpenAI call failed: {type(exc).__name__}") from None

    def responses_json(self, instructions: str, user_input: str, schema: dict) -> dict | None:
        """Structured output via the Responses API; None if the model text is not valid JSON."""
        payload = {
            "model": chat_model(),
            "instructions": instructions,
            "input": user_input,
            "store": False,
            "max_output_tokens": 800,
            "text": {"format": {"type": "json_schema", "name": "answer", "schema": schema, "strict": True}},
        }
        effort = reasoning_effort()
        if effort:
            payload["reasoning"] = {"effort": effort}
        data = self._post("/v1/responses", payload)
        texts = [
            part.get("text", "")
            for item in data.get("output", [])
            if item.get("type") == "message"
            for part in item.get("content", [])
            if part.get("type") == "output_text"
        ]
        try:
            parsed = json.loads("".join(texts))
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None

    def embeddings(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        data = self._post(
            "/v1/embeddings", {"model": model or embed_model(), "input": texts, "encoding_format": "float"}
        )
        rows = sorted(data.get("data", []), key=lambda row: row.get("index", 0))
        return [[float(x) for x in row["embedding"]] for row in rows]


class OpenAIEmbedder:
    def __init__(self, transport: Transport | None = None):
        self.model = embed_model()
        self.name = f"openai:{self.model}"
        self._client = OpenAIClient(transport)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), 100):
            out += self._client.embeddings(texts[start : start + 100], self.model)
        return out
