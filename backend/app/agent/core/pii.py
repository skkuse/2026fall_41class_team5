"""PII masking before text is passed to an LLM."""

from __future__ import annotations

import re


class PIIMasker:
    def __init__(self, names: list[str] | None = None):
        self.names = sorted((name for name in names or [] if name), key=len, reverse=True)

    def mask(self, text: str) -> str:
        for name in self.names:
            text = text.replace(name, "[이름]")
        text = re.sub(r"(이름\s*[:：]\s*)[^,，\s]+", r"\1[이름]", text)
        text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[이메일]", text)
        text = re.sub(r"(?:\+82[- ]?)?0\d{1,2}[- ]\d{3,4}[- ]\d{4}", "[전화번호]", text)
        text = re.sub(r"(?<!\d)\d{8,10}(?!\d)", "[학번]", text)
        return text


_MASKED = re.compile(r"\[(?:이름|이메일|전화번호|학번)\]\S*")


def strip_pii(question: str) -> str:
    """The question without personal data: masked values and the particles attached to them are removed.

    Used before retrieval and session memory, so a student number or e-mail never becomes a search term,
    is never remembered, and never reaches an LLM.
    """
    return re.sub(r"\s+", " ", _MASKED.sub(" ", PIIMasker().mask(question))).strip()
