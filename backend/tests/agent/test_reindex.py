"""FR-AGT-08: knowledge base reindex (notices + corpus) and meaning-based recall."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.agent import ask
from app.agent.core.index import (
    CORPUS,
    HashingEmbedder,
    KnowledgeIndex,
    collect_documents,
    cosine,
    reindex,
)
from app.contracts.chat import DeltaEvent, DoneEvent


@dataclass(frozen=True)
class FakeNotice:
    id: int
    title: str
    url: str
    posted_at: str
    deadline: str | None
    excerpt: str | None
    source_id: str = "src_test"


class FakeNoticeStore:
    def __init__(self, notices):
        self.notices = notices

    def available(self):
        return True

    def recent(self, limit=20):
        return self.notices[:limit]


@pytest.fixture(autouse=True)
def _isolated_index(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_AGENT_INDEX", str(tmp_path / "agent_index.sqlite"))


def _copy_corpus(tmp_path: Path) -> Path:
    target = tmp_path / "corpus"
    target.mkdir()
    for path in CORPUS.glob("*.md"):
        (target / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def test_hashing_embedder_is_deterministic_normalized_and_meaningful():
    e = HashingEmbedder()
    a, b, c = e.embed(["등록금은 언제 내?", "등록금 납부 일정 안내", "기숙사 입사 신청"])
    assert e.embed(["등록금은 언제 내?"])[0] == a
    assert abs(sum(x * x for x in a) - 1) < 1e-6
    assert cosine(a, b) > cosine(a, c)


def test_reindex_counts_added_unchanged_updated_removed(tmp_path):
    corpus = _copy_corpus(tmp_path)
    index = KnowledgeIndex(tmp_path / "i.sqlite")
    first = reindex(index, collect_documents(corpus, None), HashingEmbedder())
    assert (first.added, first.updated, first.removed) == (8, 0, 0)
    again = reindex(index, collect_documents(corpus, None), HashingEmbedder())
    assert (again.added, again.updated, again.removed, again.unchanged) == (0, 0, 0, 8)
    (corpus / "05_exchange.md").write_text(
        "# 데모 공지: 교환학생 안내\n\n파견 신청은 국제교류 공지를 보세요.\n", "utf-8"
    )
    (corpus / "08_academic_calendar.md").unlink()
    changed = reindex(index, collect_documents(corpus, None), HashingEmbedder())
    assert (changed.updated, changed.removed, changed.unchanged) == (1, 1, 6)
    assert len(index) == 7


def test_reindex_includes_crawled_notices_with_their_metadata(tmp_path):
    store = FakeNoticeStore(
        [
            FakeNotice(
                7,
                "2027학년도 등록금 납부 안내",
                "https://example.test/n/7",
                "2026-12-01",
                "2027-02-20",
                "등록금 고지서",
            )
        ]
    )
    index = KnowledgeIndex(tmp_path / "i.sqlite")
    stats = reindex(index, collect_documents(_copy_corpus(tmp_path), store), HashingEmbedder())
    assert stats.added == 9
    doc, _ = index.search("등록금 고지서는 언제 나와?", HashingEmbedder(), k=1)[0]
    assert doc.kind == "notice" and doc.url == "https://example.test/n/7" and doc.deadline == "2027-02-20"


def test_changing_the_embedder_reembeds_everything(tmp_path):
    class Other(HashingEmbedder):
        name = "other-v1"

    index = KnowledgeIndex(tmp_path / "i.sqlite")
    docs = collect_documents(_copy_corpus(tmp_path), None)
    reindex(index, docs, HashingEmbedder())
    stats = reindex(index, docs, Other())
    assert stats.updated == 8 and stats.unchanged == 0


def test_reindex_entry_point_uses_the_configured_index(tmp_path, monkeypatch):
    from app import agent

    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    stats = agent.reindex()
    assert stats.added == 8 and stats.embedder == HashingEmbedder.name


def collect(question):
    async def run():
        return [event async for event in ask("demo-user", "s-index", question)]

    events = asyncio.run(run())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.fixture
def _offline_notices(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))


class ConceptEmbedder:
    """Deterministic stand-in for a semantic embedder: maps wording to shared concepts."""

    name = "openai:test-embedding"
    CONCEPTS = (("졸업", "학점", "이수"), ("장학", "국장", "한국장학재단"))

    def embed(self, texts):
        out = []
        for text in texts:
            vector = [float(any(word in text for word in words)) for words in self.CONCEPTS]
            out.append(vector + [0.0 if any(vector) else (0.0 if "?" in text else 1.0)])
        return out


@pytest.fixture
def semantic(monkeypatch):
    from app.agent.agents import knowledge

    monkeypatch.setattr(knowledge, "default_embedder", ConceptEmbedder)


def test_meaning_based_recall_answers_when_keywords_do_not_overlap(_offline_notices, semantic):
    text, done = collect("이수 기준이 궁금해?")
    assert done.status == "answered", text
    assert "의미가 가장 가까운" in text
    assert [s.title for s in done.sources] == ["[데모] 졸업 요건 안내"]


@pytest.mark.parametrize("question", ["학생식당 오늘 메뉴 알려줘?", "주차장 위치 알려줘?", "동방 열쇠 어디서 받아?"])
def test_unrelated_questions_stay_held_with_semantic_recall(_offline_notices, semantic, question):
    _, done = collect(question)
    assert done.status == "held"


def test_semantic_recall_respects_the_deadline_rule(_offline_notices, semantic):
    _, done = collect("졸업 학점 마감은 언제까지야?")
    assert done.status == "held"  # the graduation source has no deadline


def test_offline_embedder_never_answers_from_semantic_recall(_offline_notices):
    _, done = collect("이수 기준이 궁금해?")
    assert done.status == "held"


class RegistrationEmbedder(ConceptEmbedder):
    name = "openai:test-embedding-registration"
    CONCEPTS = (*ConceptEmbedder.CONCEPTS, ("수강",))


def test_semantic_recall_does_not_drop_a_qualifier_the_student_asked_for(_offline_notices, monkeypatch):
    """Paid-run finding (12/06): 계절학기 수강신청 was answered from the regular registration notice."""
    from app.agent.agents import knowledge

    monkeypatch.setattr(knowledge, "default_embedder", RegistrationEmbedder)
    _, done = collect("계절학기 수강신청 언제야?")
    assert done.status == "held"


def test_missing_qualifiers_lists_only_asked_words_absent_from_the_source():
    from app.agent.core.evidence import missing_qualifiers

    assert missing_qualifiers("계절학기 수강신청 언제야?", "수강신청 일정 안내 2월 28일") == ["계절학기"]
    assert missing_qualifiers("계절학기 수강신청 언제야?", "동계 계절학기 수강신청 안내") == []
    assert missing_qualifiers("수강신청 언제야?", "수강신청 일정 안내") == []


def test_ready_index_refreshes_when_the_day_or_notices_change(monkeypatch, tmp_path):
    """#1/#55: notice deadlines are re-read for today, so a stored index must not keep yesterday's dates."""
    from app.agent.core import index as idx

    monkeypatch.setenv("CP_AGENT_INDEX", str(tmp_path / "i.sqlite"))
    notices = tmp_path / "n.db"
    notices.write_bytes(b"")
    monkeypatch.setenv("CP_NOTICES_DB", str(notices))
    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-08")
    idx._FRESH.clear()
    calls = []
    real = idx.reindex_default
    monkeypatch.setattr(idx, "reindex_default", lambda e=None: calls.append(1) or real(e))
    embedder = idx.HashingEmbedder()
    idx.ready_index(embedder)
    idx.ready_index(embedder)
    assert len(calls) == 1  # same day, same notices: built once
    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-09")
    idx.ready_index(embedder)
    assert len(calls) == 2
    import os

    os.utime(notices, (1, 1))
    idx.ready_index(embedder)
    assert len(calls) == 3
