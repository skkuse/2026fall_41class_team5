"""Ranked retrieval over real crawled notices (read-only via app.features.notices)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date

from app.features.notices import NoticeStore, RealNotice

from ..core.evidence import Evidence, EvidenceValidator

# Topic vocabulary: a question hitting any keyword prefers notices that mention the same topic.
TOPICS: dict[str, tuple[str, ...]] = {
    "scholarship": ("장학",),
    "registration": ("수강신청", "수강정정", "수강 정정"),
    "calendar": ("학사일정", "개강", "종강", "계절학기", "학점교류"),
    "leave": ("휴학", "복학"),
    "dormitory": ("기숙사", "생활관"),
    "tuition": ("등록금", "납부"),
    "exchange": ("교환학생", "교환"),
}
STOPWORDS = frozenset(
    "알려줘 알려주세요 알려 언제 언제까지 어떻게 뭐야 궁금해 궁금 있어 있나요 해줘 방법 신청 일정 공지 안내 최근 관련 "
    "무슨 어디 하는 하나요 인가요 이야 야 좀 요".split()
)
_PARTICLE = re.compile(r"(?:에서|까지|부터|으로|에는|이야|은요|[은는이가을를에의도로와과요야?])$")
RECENCY_HALF_LIFE_DAYS = 30.0
MIN_RELEVANCE = 2.0


@dataclass(frozen=True)
class ScoredNotice:
    notice: RealNotice
    relevance: float
    score: float
    evidence_kind: str = "unrelated"
    coverage: float = 0.0
    open: bool = True
    status: str = "open"


def query_terms(question: str) -> list[str]:
    terms: list[str] = []
    for raw in re.split(r"[\s,.!?]+", question):
        term = _PARTICLE.sub("", raw)
        if len(term) >= 2 and term not in STOPWORDS and raw not in STOPWORDS and term not in terms:
            terms.append(term)
    return terms


def question_topics(question: str) -> list[tuple[str, ...]]:
    return [words for words in TOPICS.values() if any(w in question for w in words)]


def _qualifier_penalty(title: str, question: str) -> float:
    """A notice for a narrower case (정정, 계절학기, 결과...) ranks below the general one unless the question asks for it."""
    from ..core.evidence import _load_config, alternatives

    compact = re.sub(r"\s+", "", question).casefold()
    penalty = 0.0
    for word in _load_config().get("qualifiers") or ():
        word = str(word)
        if word in title and not any(alt in compact for alt in alternatives(word)):
            penalty += 4.0
    return penalty


def stale_days_default() -> int:
    return int(os.getenv("CP_NOTICE_STALE_DAYS", "45"))


class NoticeSearchTool:
    source = "notices"

    def __init__(self, store: NoticeStore | None = None, today: date | None = None, pool: int = 500):
        self.store = store or NoticeStore()
        self.today = today
        self.pool = pool

    def _age_days(self, posted_at: str, today: date) -> int:
        try:
            return max((today - date.fromisoformat(posted_at[:10])).days, 0)
        except ValueError:
            return 3650

    def search(self, question: str, limit: int = 3) -> list[ScoredNotice]:
        terms = query_terms(question)
        topics = question_topics(question)
        if not terms and not topics:
            return []
        today = self.today or date.today()
        scored: list[ScoredNotice] = []
        validator = EvidenceValidator(today=today)
        for notice in self.store.recent(self.pool):
            title, body = notice.title, notice.excerpt or ""
            relevance = sum(3.0 if t in title else 1.0 if t in body else 0.0 for t in terms)
            for words in topics:
                relevance += 4.0 if any(w in title for w in words) else 2.0 if any(w in body for w in words) else 0.0
            if relevance < MIN_RELEVANCE:
                continue
            boost = 2.0 * 0.5 ** (self._age_days(notice.posted_at, today) / RECENCY_HALF_LIFE_DAYS)
            boost -= _qualifier_penalty(title, question)
            checked = validator.validate(
                question,
                [Evidence(title, body, notice.source_id, notice.url, notice.posted_at, notice.deadline, notice.label)],
            ).matches[0]
            # Retrieval may keep partial matches so callers can label them, but
            # the GuideAgent must only answer from exact validated evidence.
            scored.append(
                ScoredNotice(
                    notice, relevance, relevance + boost, checked.kind, checked.coverage, checked.open, checked.status
                )
            )
        scored.sort(key=lambda s: (-s.score, -s.notice.id))
        return scored[:limit]

    def age_days(self, notice: RealNotice) -> int:
        return self._age_days(notice.posted_at, self.today or date.today())
