"""Domain-neutral retrieval evidence normalization and validation.

This module is deliberately extractive: it never invents facts and it refuses
to promote a loosely related result into answer evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

_CONFIG = Path(__file__).resolve().parents[3] / "config" / "agent" / "evidence.yaml"
_PARTICLES = re.compile(r"(에서|까지|부터|으로|에는|은요|이랑|랑|[은는이가을를에의도로와과요야?])$")
_SPACE = re.compile(r"\s+")
_STOPWORDS = frozenset(
    "알려줘 알려주세요 언제 언제까지 어떻게 뭐야 궁금해 궁금 있어 있나요 해줘 공지 안내 최근 관련 무슨 어디 하는 하나요 인가요 이야 야 좀 요 지원 모집 마감일 추천 추천해줘 추천할 만한 언제인가 언제인가요 언제예요 언제야 누구야 누구예요 몇시 방법은 어떻게해 신청은 마감 알려줄래 알려줄래요 알려줄수있어 안녕 안녕하세요 그리고 하고 싶어 싶어요 싶은데".split()
)


_CACHE: dict[str, Any] = {"key": None, "value": {}}


def _load_config() -> dict[str, Any]:
    """Parse evidence.yaml once per file change (keyed by mtime and size); callers must not mutate it."""
    try:
        stat = _CONFIG.stat()
    except OSError:
        return {}
    key = (str(_CONFIG), stat.st_mtime_ns, stat.st_size)
    if _CACHE["key"] != key:
        try:
            value = yaml.safe_load(_CONFIG.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            value = {}
        _CACHE["key"], _CACHE["value"] = key, value
    return _CACHE["value"]


@dataclass(frozen=True)
class Query:
    raw: str
    terms: tuple[str, ...]
    intent: str


def _expand_aliases(text: str, aliases: dict[str, str]) -> str:
    """Replace a whole-word alias (국장, 국장은) by its official word; 한국장학재단 is left alone."""
    words = []
    for word in text.split(" "):
        bare = _PARTICLES.sub("", word)
        target = aliases.get(bare)
        words.append(target + word[len(bare) :] if target else word)
    return " ".join(words)


def normalize_query(raw: str) -> Query:
    config = _load_config()
    compact = _expand_aliases(
        _SPACE.sub(" ", raw.strip()), {str(k): str(v) for k, v in (config.get("aliases") or {}).items()}
    )
    synonyms = config.get("synonyms", {})
    intent = "general"
    terms: list[str] = []
    for intent_name, values in synonyms.items():
        if any(value in compact for value in values):
            intent = intent_name
            # Preserve multiword concepts in their compact and spaced forms.
            for value in values:
                if value in compact:
                    terms.append(value.replace(" ", ""))
    for token in re.split(r"[\s,.!?]+", compact):
        if token in _STOPWORDS:  # "알려주세요" must not become "알려주세" after the particle strip
            continue
        stripped = _PARTICLES.sub("", token).replace(" ", "")
        token = stripped if len(stripped) >= 2 else token.replace(" ", "")
        if len(token) >= 2 and token not in _STOPWORDS and token not in terms:
            terms.append(token)
    # A configured synonym is a key term, while particles/stopwords are not.
    return Query(raw=raw, terms=tuple(terms), intent=intent)


def _generic_terms() -> frozenset[str]:
    return frozenset(str(t).casefold() for t in _load_config().get("generic_terms", ()))


# Verb endings and particles after a generic stem: 신청해, 신청하려면, 기간이, 일정은 are still generic.
_GENERIC_TAIL = re.compile(
    r"(까지|해|해요|하나요|하려면|하면|해야|하는|할|했어|은|는|이|가|을|를|도|요|야|이야|예요|이에요)?"
)
# "졸업하려면" asks about 졸업; "가려면", "받으려면", "들어야" are the verb of the question, not its topic.
_VERB_TAIL = re.compile(r"(하려면|하면|해야|하는|하고|할때|하기|해서|했는데)$")
_BARE_VERB = re.compile(r"(으려면|려면|어야|아야|여야)$")


def _stem(term: str) -> str | None:
    match = _VERB_TAIL.search(term)
    if match and match.start() >= 2:
        return term[: match.start()]
    if _BARE_VERB.search(term):
        return None
    return term


def _is_generic(term: str, generic: frozenset[str]) -> bool:
    return any(term.startswith(g) and _GENERIC_TAIL.fullmatch(term[len(g) :]) for g in generic)


def _topic_terms(terms: list[str]) -> list[str]:
    """Query terms that name what is asked about; generic action words (신청, 기간, 일정...) are dropped.

    Synonym groups count once: "국가장학금 장학금" needs a source containing either, so the shorter
    synonym is dropped when a longer term already contains it.
    """
    generic = _generic_terms()
    stems = [_stem(t) for t in terms]
    topic = list(dict.fromkeys(t for t in stems if t and not _is_generic(t, generic)))
    return [t for t in topic if not any(t != other and t in other for other in topic)]


def alternatives(term: str) -> set[str]:
    """The term and its equivalents from a synonym group in evidence.yaml (드랍 → 수강신청변경, dormitory → 기숙사).

    A broader member contained in the term is not an equivalent: 국가장학금 is not answered by any "장학금".
    """
    out = {term}
    if len(term) > 2 and term[-1] in "이가은는을를":  # "학점이야" keeps one particle after the first strip
        out.add(term[:-1])
    for values in (_load_config().get("synonyms") or {}).values():
        group = {re.sub(r"\s+", "", str(v)).casefold() for v in values}
        if term in group:
            out |= {member for member in group if not (member != term and member in term)}
    return out


def missing_qualifiers(raw_query: str, source_text: str) -> list[str]:
    """Qualifier words (계절학기, 대학원...) the question asks for but the source never mentions.

    A source for the general case does not answer a narrower question: 계절학기 수강신청 is not 수강신청.
    """
    compact_query = re.sub(r"\s+", "", raw_query).casefold()
    compact_source = re.sub(r"\s+", "", source_text).casefold()
    missing = []
    for word in _load_config().get("qualifiers") or ():
        alts = alternatives(re.sub(r"\s+", "", str(word)).casefold())
        if any(alt in compact_query for alt in alts) and not any(alt in compact_source for alt in alts):
            missing.append(str(word))
    return missing


def topic_coverage(raw_query: str, haystack: str) -> float | None:
    """Share of the query's topic terms present in the haystack; None when the query has no topic word."""
    topic = _topic_terms([t.casefold() for t in normalize_query(raw_query).terms])
    if not topic:
        return None
    return sum(any(alt in haystack for alt in alternatives(term)) for term in topic) / len(topic)


def query_has_sufficient_match(raw_query: str, texts: list[str], min_coverage: float | None = None) -> bool:
    """Return whether at least one candidate covers the query's meaningful terms.

    This is shared by structured tool branches (activities, deadlines, courses)
    so a non-empty result cannot become an answer merely because the tool had
    fallback rows.  The notice path uses the same term normalization through
    ``EvidenceValidator``.
    """
    query = normalize_query(raw_query)
    if not query.terms:
        return bool(texts)
    threshold = min_coverage if min_coverage is not None else EvidencePolicy().values()[0]
    configured = _load_config().get("synonyms", {}).get(query.intent, ())
    generic_only = query.intent != "general" and all(
        term in {str(value).replace(" ", "") for value in configured} for term in query.terms
    )
    for text in texts:
        haystack = re.sub(r"\s+", "", text).casefold()
        coverage = sum(term.casefold() in haystack for term in query.terms) / len(query.terms)
        if coverage >= threshold or (generic_only and coverage > 0):
            return True
    return False


@dataclass(frozen=True)
class Evidence:
    title: str
    body: str
    source: str
    url: str
    date: str | None
    deadline: str | None = None
    identity: str | None = None

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.body}"


@dataclass(frozen=True)
class EvidencePolicy:
    min_coverage: float | None = None
    min_count: int | None = None

    def values(self) -> tuple[float, int]:
        config = _load_config()
        return (
            self.min_coverage if self.min_coverage is not None else float(config.get("min_key_term_coverage", 0.75)),
            self.min_count if self.min_count is not None else int(config.get("min_evidence_count", 1)),
        )


@dataclass(frozen=True)
class EvidenceMatch:
    evidence: Evidence
    kind: str
    coverage: float
    score: float
    open: bool = True
    status: str = "open"


@dataclass(frozen=True)
class EvidenceResult:
    query: Query
    matches: list[EvidenceMatch]
    sufficient: bool
    reasons: tuple[str, ...]

    @property
    def cited(self) -> list[Evidence]:
        """Only evidence selected by the validator may be cited."""
        return [match.evidence for match in self.matches if match.kind == "exact" and match.open]


class EvidenceValidator:
    def __init__(self, policy: EvidencePolicy | None = None, today: date | None = None):
        self.policy = policy or EvidencePolicy()
        self.today = today or date.today()

    def validate(self, raw_query: str, evidence: list[Evidence]) -> EvidenceResult:
        query = normalize_query(raw_query)
        threshold, minimum = self.policy.values()
        matches: list[EvidenceMatch] = []
        for item in evidence:
            haystack = re.sub(r"\s+", "", item.text).casefold()
            covered = sum(1 for term in query.terms if term.casefold() in haystack)
            plain = covered / len(query.terms) if query.terms else 0.0
            topical = topic_coverage(raw_query, haystack)
            if topical is None:
                coverage = plain / 2  # only generic words ("신청 기간"): never enough to answer
            elif topical > 0:
                coverage = topical  # generic words (신청, 방법, 기간) never decide relevance
            else:
                coverage = plain / 2  # shares only generic words: at most a labelled partial match
            kind = "exact" if coverage >= threshold else "partial" if coverage > 0 else "unrelated"
            open_status = True
            status = "open"
            if item.deadline:
                try:
                    open_status = date.fromisoformat(item.deadline[:10]) >= self.today
                    status = "open" if open_status else "expired"
                except ValueError:
                    status = "unknown_deadline"
            score = coverage + (0.25 if item.title else 0)
            matches.append(EvidenceMatch(item, kind, coverage, score, open_status, status))
        matches.sort(key=lambda match: (-match.score, match.evidence.title))
        reasons: list[str] = []
        usable = [m for m in matches if m.kind == "exact" and m.open]
        if len(usable) < minimum:
            reasons.append("evidence_count")
        if usable and any(not m.evidence.source or not m.evidence.url or not m.evidence.date for m in usable):
            reasons.append("source_metadata")
        # Missing metadata still matters when there is only a single candidate.
        if not usable and any(
            m.kind == "exact" and (not m.evidence.source or not m.evidence.url or not m.evidence.date) for m in matches
        ):
            reasons.append("source_metadata")
        return EvidenceResult(query, matches, not reasons, tuple(dict.fromkeys(reasons)))
