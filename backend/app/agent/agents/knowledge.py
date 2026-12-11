"""Knowledge agent: official notices first, then the labelled demo corpus, then semantic recall (FR-AGT-01).

Every answer line passes the Verifier; a failed draft is reset and retried once, then the turn is held (FR-AGT-05).
"""

from __future__ import annotations

import re
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date
from pathlib import Path

from app.contracts import chat as C
from app.features.notices import NoticeStore

from ..core.evidence import alternatives, missing_qualifiers, normalize_query
from ..core.index import (
    CORPUS,
    DEMO_CORPUS_URL,
    corpus_stem,
    corpus_title,
    default_embedder,
    ready_index,
    render_corpus,
)
from ..core.llm import RETRY_PROBE, LLMClient
from ..core.tools import ToolRegistry
from ..core.verifier import SourceText
from ..tools.notices import NoticeSearchTool, ScoredNotice
from .common import (
    _SEMANTIC_NOTE,
    HELD_DEPARTMENT,
    NOTICE_DB,
    UNVERIFIED_TEXT,
    NoticeRecord,
    Turn,
    _asks_deadline,
    _change_lines,
    _same_topic,
    _semantic_threshold,
    _topic_terms,
    _verified,
)

_SYNTHETIC_NOTE = "※ 실제 공지에서 관련 내용을 찾지 못해 데모(합성) 자료로 안내해요."


def _deciding_source(sources: list[SourceText]) -> SourceText | None:
    """The source whose deadline the answer reports: the newest of two notices on the same topic (a change notice),
    otherwise the best-ranked notice that has a deadline."""
    dated = [s for s in sources if s.deadline]
    if len(dated) >= 2 and _same_topic(dated[0].title, dated[1].title):
        return max(dated, key=lambda s: s.posted_at or "")
    return dated[0] if dated else None


def notice_source_text(n) -> str:
    """The only text a real-notice answer may draw facts from (title, dates, parsed deadline, excerpt)."""
    parts = [n.title, f"게시일 {n.posted_at}"]
    if n.deadline:
        parts.append(f"마감일 {n.deadline}")
    if n.excerpt:
        parts.append(n.excerpt)
    return "\n".join(parts)


def notice_answer(hits: list[ScoredNotice]) -> tuple[list[SourceText], list[dict[str, object]]]:
    """Extractive, rule-built answer lines for real notices; each line is re-checked by the Verifier."""
    sources: list[SourceText] = []
    lines: list[dict[str, object]] = []
    for i, hit in enumerate(hits[:2], 1):
        n = hit.notice
        sources.append(
            SourceText(i, notice_source_text(n), True, n.title, n.url, n.posted_at, n.deadline, n.briefing_id)
        )
        lines.append({"text": f"「{n.title}」 공지 (게시일 {n.posted_at}) [{i}].", "citations": [i]})
        if n.deadline:
            kind = "마감일" if n.deadline_certain else "마감일 후보(공지에서 추출, 확정 아님)"
            state = " (기한이 지나 현재 신청 가능한 공지가 아니에요)" if not hit.open else ""
            lines.append({"text": f"공지에서 파싱된 {kind}: {n.deadline}{state} [{i}].", "citations": [i]})
        else:
            lines.append({"text": "이 공지에서 마감일을 확인하지 못했어요. 원문을 확인해 주세요.", "citations": []})
        if n.excerpt:
            lines.append({"text": f"공지 내용 일부: {n.excerpt} [{i}].", "citations": [i]})
    return sources, lines


def corpus_source(index: int, path: Path, text: str, db_deadlines: dict[int, tuple[str, str]]) -> SourceText:
    """A demo corpus file as a source. When the DB holds the same notice (same id and topic), its deadline wins."""
    notice = NOTICE_DB.get(path.stem, NoticeRecord())
    title = corpus_title(path, text)
    deadline = notice.deadline
    db = db_deadlines.get(notice.notice_id) if notice.notice_id else None
    if db and _same_topic(db[0], title):
        deadline = db[1]
    return SourceText(
        index,
        render_corpus(text, deadline),
        True,
        title,
        f"{DEMO_CORPUS_URL}{path.stem}",
        notice.posted_at,
        deadline,
        notice.notice_id,
    )


def db_deadlines(registry: ToolRegistry) -> dict[int, tuple[str, str]]:
    """(title, certain deadline) of today's DB notices by notice id; empty when the briefing service fails."""
    try:
        cards = registry.call("briefing_deadlines")
    except Exception:
        return {}
    return {c.briefingId: (c.title, str(c.deadline)) for c in cards if c.deadline and c.deadlineCertain}


def _score(compact: str, terms: list[str], topic: list[str]) -> int:
    """Matched query terms; a topic term counts when any of its synonyms matches (scholarship → 장학금)."""
    plain = sum(term in compact for term in terms if term not in topic)
    return plain + sum(any(alt in compact for alt in alternatives(term)) for term in topic)


_WRITTEN_DATE = re.compile(r"\d{1,2}월\s*\d{1,2}일|\d{4}-\d{2}-\d{2}")


def _has_deadline(source: SourceText) -> bool:
    """A deadline field, or a date written in the text (the Verifier still checks the copied date)."""
    return bool(source.deadline or _WRITTEN_DATE.search(source.text))


def search_corpus(question: str, deadlines: dict[int, tuple[str, str]] | None = None) -> list[SourceText]:
    """Rank the demo corpus by key terms; spacing is ignored ("졸업요건" matches "졸업 요건")."""
    terms = [term.casefold() for term in normalize_query(question).terms]
    topic = _topic_terms([t for t in terms if t != RETRY_PROBE])
    ranked: list[tuple[int, Path, str]] = []
    for path in sorted(CORPUS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        compact = re.sub(r"\s+", "", text).casefold()
        # Every topic term must appear (or a configured synonym of it): "계절학기 수강신청" is not answered by the
        # regular registration notice, and "휴학 신청" is not answered by any notice that merely says "신청".
        if topic and not all(any(alt in compact for alt in alternatives(term)) for term in topic):
            continue
        score = _score(compact, terms, topic)
        if score:
            ranked.append((score, path, text))
    if not ranked and len(topic) >= 2 and _JOINED.search(question):
        ranked = _one_source_per_topic(topic, terms)
    ranked.sort(key=lambda item: (-item[0], item[1].name))
    return [corpus_source(index, path, text, deadlines or {}) for index, (_, path, text) in enumerate(ranked[:2], 1)]


# "A 그리고 B", "A랑 B", "A, B": two questions in one message.
_JOINED = re.compile(r"그리고|및|,|랑\s|하고\s|이랑\s")


def _one_source_per_topic(topic: list[str], terms: list[str]) -> list[tuple[int, Path, str]]:
    """For a two-part question: the best source for each topic, but only when every topic has one."""
    picked: dict[Path, tuple[int, Path, str]] = {}
    for term in topic[:2]:
        best = None
        for path in sorted(CORPUS.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            compact = re.sub(r"\s+", "", text).casefold()
            if any(alt in compact for alt in alternatives(term)):
                score = _score(compact, terms, topic)
                if best is None or score > best[0]:
                    best = (score, path, text)
        if best is None:
            return []
        picked[best[1]] = best
    return list(picked.values())


def semantic_hit(question: str, deadlines: dict[int, tuple[str, str]] | None = None) -> SourceText | None:
    """Meaning-based recall from the reindexed knowledge base, only above the configured similarity."""
    try:
        embedder = default_embedder()
        threshold = _semantic_threshold(embedder.name)
        if threshold > 1:  # embedder family not trusted for semantic recall (e.g. offline hashes)
            return None
        found = ready_index(embedder).search(question, embedder, k=1)
    except Exception:  # index or embedding failure: fall back to holding the answer
        return None
    if not found or found[0][1] < threshold:
        return None
    doc = found[0][0]
    if missing_qualifiers(question, f"{doc.title} {doc.text}"):
        return None  # a general source does not answer a narrower question (계절학기 수강신청)
    stem = corpus_stem(doc.url)
    path = CORPUS / f"{stem}.md"
    if stem is not None and path.is_file():
        return corpus_source(1, path, path.read_text(encoding="utf-8"), deadlines or {})
    return SourceText(1, doc.text, True, doc.title, doc.url, doc.posted_at, doc.deadline, doc.notice_id)


class KnowledgeAgent:
    name = "knowledge"

    def __init__(
        self,
        llm: LLMClient,
        budget_seconds: float,
        notice_store: NoticeStore | None,
        today: date | None,
        stale_days: int,
    ):
        self.llm = llm
        self.budget_seconds = budget_seconds
        self.notice_store = notice_store
        self.today = today
        self.stale_days = stale_days

    def stale_note(self, hits: list[ScoredNotice], tool: NoticeSearchTool) -> str | None:
        freshest = min(tool.age_days(h.notice) for h in hits)
        if freshest > self.stale_days:
            return f"※ 찾은 가장 최근 공식 공지도 오래된 자료예요 (게시 후 {freshest}일 경과). 최신 내용은 원문이나 담당 부서에 확인해 주세요."
        return None

    async def notices(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        """Official notices first (FR-F2-05). Answers and finishes on exact evidence; otherwise leaves a partial note."""
        if turn.notices_checked:
            return
        turn.notices_checked = True
        question, trace = turn.question, turn.trace
        tool = NoticeSearchTool(self.notice_store, self.today)
        try:
            hits = await turn.registry.acall("notice_search", question)
        except Exception:
            hits = []
        if not hits:
            return
        exact = [hit for hit in hits if hit.evidence_kind == "exact"]
        partial = [hit for hit in hits if hit.evidence_kind == "partial"]
        if not exact:
            if partial:
                turn.partial_note = (
                    f"질문과 일부만 일치하는 자료(부분 일치)는 참고용으로만 표시할게요: 「{partial[0].notice.title}」."
                )
            return
        sources, lines = notice_answer(exact)
        lines += _change_lines(exact[:2])
        verified = _verified(trace, sources, lines)
        if not verified.ok:
            return
        for hit in exact[:2]:
            trace.add("source", source_id=hit.notice.label)
        for line in verified.lines:
            yield C.DeltaEvent(text=line.text)
        note = self.stale_note(exact[:2], tool)
        if note:
            trace.add("stale", days=min(tool.age_days(h.notice) for h in exact[:2]))
            yield C.DeltaEvent(text=note)
        dated = _deciding_source(sources)
        turn.finish("passed")
        yield C.DoneEvent(
            chatId=turn.chat_id,
            status="answered",
            sources=[C.Source(title=s.title, url=s.url, postedAt=s.posted_at) for s in sources],
            deadline=dated.deadline if dated else None,
            deadlineNoticeId=dated.notice_id if dated else None,
        )

    async def run(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        async for event in self.notices(turn):
            yield event
        if turn.finished:
            return
        question, trace = turn.question, turn.trace
        partial_note = turn.partial_note
        deadlines = db_deadlines(turn.registry)
        # Only generic words ("신청 기간") name no topic: no source can be about it, so the turn is held.
        has_topic = bool(_topic_terms([t.casefold() for t in normalize_query(question).terms if t != RETRY_PROBE]))
        matched = search_corpus(question, deadlines) if has_topic else []
        # Renumber after filtering so an answer's [1] always points at a source that is kept.
        sources = [replace(s, id=i) for i, s in enumerate(matched, 1)]
        # A deadline question is only answered when a source carries a deadline (no "check the notice" answer).
        if _asks_deadline(question) and not any(_has_deadline(s) for s in sources):
            sources = []
        semantic_note: str | None = None
        if not sources:
            hit = semantic_hit(question, deadlines)
            if hit is not None and not (_asks_deadline(question) and not _has_deadline(hit)):
                trace.add("retrieval", mode="semantic")
                sources, semantic_note = [hit], _SEMANTIC_NOTE
        if not sources:
            for event in turn.held(turn.no_source_text(), department=HELD_DEPARTMENT):
                yield event
            return
        context = "\n".join(f"[{source.id}] {source.text}" for source in sources)
        for attempt in range(2):
            if time.monotonic() - turn.started > self.budget_seconds:
                turn.finished = True  # the chat router reports the timeout; nothing more is said here
                yield C.ErrorEvent(code="TIMEOUT", message="답변 시간이 초과되었어요.", retryable=True)
                return
            if attempt:
                yield C.StatusEvent(stage="retrying", detail="검증에 실패해 다시 작성하고 있어요")
                yield C.ResetEvent()
            yield C.StatusEvent(stage="verifying", detail="공식 출처를 확인하고 있어요")
            lines = await self.llm.generate(question, context)
            fallback_error = getattr(self.llm, "last_error", None)
            if fallback_error:
                trace.add("llm", provider="offline_fallback", reason=fallback_error)
                self.llm.last_error = None
            result = _verified(trace, sources, lines)
            if result.ok and result.lines:
                for source in sources:
                    trace.add("source", source_id=source.url)
                if partial_note:
                    yield C.DeltaEvent(text=partial_note)
                if semantic_note:
                    yield C.DeltaEvent(text=semantic_note)
                if any(corpus_stem(source.url) is not None for source in sources):
                    yield C.DeltaEvent(text=_SYNTHETIC_NOTE)
                for line in result.lines:
                    yield C.DeltaEvent(text=line.text)
                # List only the sources the answer actually cites, in citation order.
                by_id = {source.id: source for source in sources}
                cited = dict.fromkeys(int(c) for line in lines for c in line.get("citations", []))
                selected = [by_id[c] for c in cited if c in by_id][:2] or sources[:1]
                deadline_source = next((source for source in selected if source.deadline), None)
                turn.finish("passed")
                yield C.DoneEvent(
                    chatId=turn.chat_id,
                    status="answered",
                    sources=[C.Source(title=s.title, url=s.url, postedAt=s.posted_at) for s in selected],
                    deadline=deadline_source.deadline if deadline_source else None,
                    deadlineNoticeId=deadline_source.notice_id
                    if deadline_source and deadline_source.deadline
                    else None,
                )
                return
            if result.ok and not lines:
                # The model found nothing in the sources to say: a second draft would say nothing either.
                trace.add("empty_draft", attempt=attempt + 1)
                break
        for event in turn.held(UNVERIFIED_TEXT, department=HELD_DEPARTMENT):
            yield event


class NoticesAgent:
    """The official-notice step on its own, so a plan can consult notices before the briefing (FR-F2-05)."""

    name = "notices"

    def __init__(self, knowledge: KnowledgeAgent):
        self.knowledge = knowledge

    async def run(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        async for event in self.knowledge.notices(turn):
            yield event
