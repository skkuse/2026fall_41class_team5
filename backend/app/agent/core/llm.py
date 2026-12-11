from __future__ import annotations

import asyncio
import re
from typing import Protocol

from .evidence import normalize_query
from .openai_client import OpenAIClient, Transport, paid_enabled
from .pii import PIIMasker

# Context blocks are written as "[n] text"; unnumbered context counts as source 1.
_BLOCK = re.compile(r"^\[(\d+)\]\s?", re.M)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_MAX_LINES = 3


class LLMClient(Protocol):
    async def generate(self, question: str, context: str) -> list[dict[str, object]]: ...


def _blocks(context: str) -> list[tuple[int, str]]:
    marks = list(_BLOCK.finditer(context))
    if not marks:
        return [(1, context)]
    ends = [m.start() for m in marks[1:]] + [len(context)]
    return [(int(m.group(1)), context[m.end() : end]) for m, end in zip(marks, ends, strict=True)]


def _sentences(text: str) -> list[str]:
    body = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return [s.strip() for s in _SENTENCE_END.split(" ".join(body)) if s.strip()]


# Test probe: a question containing it makes OfflineLLM return one unverifiable draft first (reset path).
RETRY_PROBE = "리셋"


class OfflineLLM:
    """Deterministic, network-free stand-in: it only copies sentences out of the cited context."""

    async def generate(self, question: str, context: str) -> list[dict[str, object]]:
        if RETRY_PROBE in question and not getattr(self, "retried", False):
            self.retried = True
            return [{"text": "검증할 수 없는 날짜는 12월 99일까지예요 [9].", "citations": [9]}]
        terms = [t.casefold() for t in normalize_query(question).terms]
        candidates: list[tuple[int, int, str, int]] = []  # (-score, order, sentence, source id)
        for source_id, text in _blocks(context):
            for sentence in _sentences(text):
                compact = re.sub(r"\s+", "", sentence).casefold()
                candidates.append((-sum(t in compact for t in terms), len(candidates), sentence, source_id))
        if not candidates:
            return []
        matched = [c for c in candidates if c[0] < 0] or candidates[:1]
        chosen = sorted(sorted(matched)[:_MAX_LINES], key=lambda c: c[1])
        return [{"text": f"{s.rstrip('.')} [{n}].", "citations": [n]} for _, _, s, n in chosen]


_INSTRUCTIONS = (
    "너는 성균관대학교 신입생 도우미 Campus Pilot이다. 아래 [번호] 자료만 근거로 한국어로 1~3문장 답한다. "
    "모든 문장 끝에 근거 자료 번호를 [번호] 형태로 붙이고 citations에도 같은 번호를 넣는다. "
    "날짜·시간·금액·숫자·전화번호·이메일은 자료에 쓰인 표기 그대로 옮긴다. "
    "자료에 없는 내용은 추측하지 않는다. 질문의 일부만 자료에 있으면 자료에 있는 관련 내용(일정·신청처·안내처)을 전한다. "
    "자료가 질문과 전혀 관련이 없을 때만 lines를 빈 배열로 돌려준다."
)
_SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "citations": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["text", "citations"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["lines"],
    "additionalProperties": False,
}


class OpenAILLM:
    """Paid LLM (opt-in). Only the PII-masked question and the cited official context are sent."""

    def __init__(self, transport: Transport | None = None):
        self._client = OpenAIClient(transport)  # raises unless CP_ALLOW_PAID_LLM=1 and a key exist
        self._masker = PIIMasker()

    async def generate(self, question: str, context: str) -> list[dict[str, object]]:
        user_input = f"질문: {self._masker.mask(question)}\n\n자료:\n{context}"
        data = await asyncio.to_thread(self._client.responses_json, _INSTRUCTIONS, user_input, _SCHEMA)
        lines = (data or {}).get("lines", [])
        out: list[dict[str, object]] = []
        for line in lines if isinstance(lines, list) else []:
            text, citations = line.get("text"), line.get("citations")
            if isinstance(text, str) and text.strip() and isinstance(citations, list):
                out.append({"text": text.strip(), "citations": [int(c) for c in citations if isinstance(c, int)]})
        return out


class FallbackLLM:
    """Use the primary LLM; on any failure answer with the offline extractive LLM (the Verifier still checks)."""

    def __init__(self, primary: LLMClient, fallback: LLMClient):
        self.primary, self.fallback = primary, fallback
        self.last_error: str | None = None

    async def generate(self, question: str, context: str) -> list[dict[str, object]]:
        try:
            return await self.primary.generate(question, context)
        except Exception as exc:  # network/API failure must not break the chat
            self.last_error = type(exc).__name__
            return await self.fallback.generate(question, context)


def default_llm() -> LLMClient:
    return FallbackLLM(OpenAILLM(), OfflineLLM()) if paid_enabled() else OfflineLLM()
