"""Optional OpenAI-compatible LLM/embedding client for P5 (timetable conditions, course search, review summaries).

Key policy (team decision 2026-12-06): only the TA-provided shared key is used. It is read from the
environment or the gitignored `backend/.env`; nothing here ever contains or logs a key.

Enable with (backend/.env, never committed):
    CP_ALLOW_PAID_LLM=1
    OPENAI_API_KEY=<TA shared key>
    # optional: CP_LLM_MODEL=gpt-4o-mini  CP_EMBED_MODEL=text-embedding-3-small
    #           CP_LLM_BASE_URL=https://api.openai.com/v1  CP_LLM_TIMEOUT=12

Without them (or on any error/timeout) every call returns None and callers fall back to the rule-based path,
so the app and the test suite never need a key or network. Tests inject a fake with `use_client()`.
Stdlib HTTP only: prod requirements are P6-owned and do not ship httpx.
"""

from __future__ import annotations

import json
import logging
import os
import ssl
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)

_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"  # backend/.env
_KEYS = (
    "CP_ALLOW_PAID_LLM",
    "OPENAI_API_KEY",
    "CP_LLM_MODEL",
    "CP_EMBED_MODEL",
    "CP_LLM_BASE_URL",
    "CP_LLM_TIMEOUT",
)


class LLMClient(Protocol):
    name: str

    def chat_json(self, system: str, user: str) -> dict | None: ...

    def embed(self, texts: list[str]) -> list[list[float]] | None: ...


@lru_cache(maxsize=1)
def _dotenv() -> dict[str, str]:
    """Only the keys above, only from backend/.env; real environment variables win."""
    out: dict[str, str] = {}
    try:
        lines = _ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        key, sep, value = line.strip().partition("=")
        if sep and key.strip() in _KEYS and not line.lstrip().startswith("#"):
            out[key.strip()] = value.strip().strip("'\"")
    return out


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key) or _dotenv().get(key) or default


@dataclass(frozen=True)
class Config:
    api_key: str
    model: str
    embed_model: str
    base_url: str
    timeout: float

    @classmethod
    def load(cls) -> Config | None:
        if _env("CP_ALLOW_PAID_LLM") != "1" or not _env("OPENAI_API_KEY"):
            return None
        try:
            timeout = float(_env("CP_LLM_TIMEOUT", "12"))
        except ValueError:
            timeout = 12.0
        return cls(
            api_key=_env("OPENAI_API_KEY"),
            model=_env("CP_LLM_MODEL", "gpt-4o-mini"),
            embed_model=_env("CP_EMBED_MODEL", "text-embedding-3-small"),
            base_url=_env("CP_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            timeout=timeout,
        )


@lru_cache(maxsize=1)
def _ssl_context() -> ssl.SSLContext:
    """System CAs, plus certifi's bundle when installed (python.org builds on macOS ship without CA certs)."""
    try:
        import certifi
    except ImportError:  # pragma: no cover - depends on the environment
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


class OpenAIClient:
    """Minimal chat-completions (JSON mode) + embeddings over urllib. Errors -> None, never raise."""

    def __init__(self, config: Config):
        self.config = config
        self.name = config.model
        self.embed_name = config.embed_model

    def _post(self, path: str, body: dict) -> dict | None:
        req = urllib.request.Request(
            f"{self.config.base_url}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout, context=_ssl_context()) as resp:  # noqa: S310 (fixed https base)
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            # Never log the request (it carries the key); the status/type is enough to debug.
            log.warning("LLM call %s failed: %s", path, getattr(exc, "code", type(exc).__name__))
            return None

    def chat_json(self, system: str, user: str) -> dict | None:
        data = self._post(
            "/chat/completions",
            {
                "model": self.config.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
        )
        try:
            content = data["choices"][0]["message"]["content"]  # type: ignore[index]
            parsed = json.loads(content)
        except (TypeError, KeyError, IndexError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return []
        data = self._post("/embeddings", {"model": self.config.embed_model, "input": texts})
        try:
            rows = sorted(data["data"], key=lambda r: r["index"])  # type: ignore[index]
            vectors = [[float(x) for x in row["embedding"]] for row in rows]
        except (TypeError, KeyError, ValueError):
            return None
        return vectors if len(vectors) == len(texts) else None


_override: list[LLMClient | None] = []


@contextmanager
def use_client(client: LLMClient | None) -> Iterator[None]:
    """Tests/demo: force a client (or None = force offline) for the duration of the block."""
    _override.append(client)
    try:
        yield
    finally:
        _override.pop()


def client() -> LLMClient | None:
    if _override:
        return _override[-1]
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None  # a key in backend/.env must never make the test suite call the network
    config = Config.load()
    return OpenAIClient(config) if config else None


def available() -> bool:
    return client() is not None


def chat_json(system: str, user: str) -> dict | None:
    c = client()
    if c is None:
        return None
    try:
        return c.chat_json(system, user)
    except Exception:  # noqa: BLE001 - any client failure means "use the rule path"
        log.warning("LLM chat failed; falling back to rules")
        return None


def embed(texts: list[str]) -> list[list[float]] | None:
    c = client()
    if c is None:
        return None
    try:
        return c.embed(texts)
    except Exception:  # noqa: BLE001
        log.warning("embedding failed; falling back to keywords")
        return None


def model_name() -> str:
    c = client()
    return c.name if c else "offline"


def embed_model_name() -> str:
    c = client()
    return getattr(c, "embed_name", None) or (c.name if c else "offline")
