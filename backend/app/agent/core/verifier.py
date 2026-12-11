"""Small, deterministic citation and fact verifier for the F2 pipeline."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceText:
    id: int
    text: str
    read: bool = True
    title: str = ""
    url: str = ""
    posted_at: str | None = None
    deadline: str | None = None
    notice_id: int | None = None


@dataclass(frozen=True)
class Fact:
    kind: str
    value: str


@dataclass(frozen=True)
class VerificationError:
    code: str
    message: str
    line: int


@dataclass(frozen=True)
class VerifiedLine:
    text: str
    citations: tuple[int, ...]


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    lines: list[VerifiedLine]
    errors: list[VerificationError]


_DATE = re.compile(r"(?<!\d)(?:(\d{1,2})월\s*(\d{1,2})일|(\d{1,2})[./](\d{1,2})[.]?|(\d{4})-(\d{1,2})-(\d{1,2}))")
_TIME = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?:\s*(?:시|분))?")
_AMOUNT = re.compile(r"(?<![\w])(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?:원|만원|천원|달러)")
_NUMBER_UNIT = re.compile(r"(?<!\w)\d+(?:\.\d+)?\s*(?:학점|명|개|회|일|주|개월|%)")
_PHONE = re.compile(r"(?<!\d)(?:\+82[- ]?)?0\d{1,2}[- ]\d{3,4}[- ]\d{4}(?!\d)")
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w.-])")
_CITE = re.compile(r"\[(\d+)\]")


def normalize_date(value: str) -> tuple[str, str]:
    match = _DATE.search(value)
    if not match:
        return (value.strip(), "")
    month = int(match.group(1) or match.group(3) or match.group(6))
    day = int(match.group(2) or match.group(4) or match.group(7))
    year = match.group(5) or ""
    return (str(month), str(day)) if not year else (year, f"{month}-{day}")


def extract_facts(text: str) -> set[Fact]:
    facts: set[Fact] = set()
    for match in _DATE.finditer(text):
        facts.add(Fact("date", ":".join(normalize_date(match.group(0)))))
    facts.update(Fact("time", f"{int(m.group(1))}:{m.group(2)}") for m in _TIME.finditer(text))
    facts.update(Fact("amount", re.sub(r"\s+", "", m.group(0))) for m in _AMOUNT.finditer(text))
    facts.update(Fact("number_unit", re.sub(r"\s+", "", m.group(0))) for m in _NUMBER_UNIT.finditer(text))
    facts.update(Fact("phone", re.sub(r"[ -]", "", m.group(0))) for m in _PHONE.finditer(text))
    facts.update(Fact("email", m.group(0).lower()) for m in _EMAIL.finditer(text))
    return facts


class Verifier:
    def __init__(self, sources: list[SourceText]):
        self.sources = {source.id: source for source in sources}

    def verify(self, lines: list[dict[str, object] | str]) -> VerificationResult:
        errors: list[VerificationError] = []
        verified: list[VerifiedLine] = []
        citation_map: dict[int, int] = {}
        next_citation = 1
        for index, raw in enumerate(lines, 1):
            if isinstance(raw, str):
                text, citations = raw, [int(x) for x in _CITE.findall(raw)]
            else:
                text = str(raw.get("text", ""))
                citations = [int(x) for x in raw.get("citations", [])]  # type: ignore[union-attr]
            facts = extract_facts(text)
            if facts and not citations:
                errors.append(VerificationError("missing_citation", "사실 문장은 출처를 인용해야 합니다.", index))
            normalized: list[int] = []
            for citation in citations:
                source = self.sources.get(citation)
                if source is None:
                    errors.append(VerificationError("unknown_citation", f"출처 {citation}을 찾을 수 없습니다.", index))
                    continue
                if not source.read:
                    errors.append(VerificationError("unread_source", f"출처 {citation}을 읽지 않았습니다.", index))
                    continue
                source_facts = extract_facts(source.text)
                missing = facts - source_facts
                if missing:
                    errors.append(VerificationError("unsupported_fact", "인용문에 없는 사실이 포함되었습니다.", index))
                if citation not in citation_map:
                    citation_map[citation] = next_citation
                    next_citation += 1
                normalized.append(citation_map[citation])
            rewritten = _CITE.sub(lambda m: f"[{citation_map.get(int(m.group(1)), int(m.group(1)))}]", text)
            verified.append(VerifiedLine(rewritten, tuple(normalized)))
        return VerificationResult(not errors, verified, errors)
