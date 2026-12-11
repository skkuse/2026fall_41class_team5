"""Knowledge index for Ask Campus and its reindex step (FR-AGT-08).

Documents = demo corpus files + crawled notices (NoticeStore). `reindex()` re-embeds only what
changed (content hash or embedder) and drops what disappeared, so it can run after every crawl.
Embeddings are offline character n-gram hashes by default; with the opt-in paid flag they come from
OpenAI. Stored in a git-ignored SQLite file (CP_AGENT_INDEX, default backend/.agent_index.sqlite).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

_BACKEND = Path(__file__).resolve().parents[3]
CORPUS = _BACKEND / "config" / "corpus"
# Demo corpus sources use the team's synthetic-address convention (#5, #45): the web app shows them as
# "시연용 합성 출처" with a demo badge and never as a link. Indexes built before 12/07 still hold the old prefix.
DEMO_CORPUS_URL = "https://demo.skku.edu/corpus/"
LEGACY_CORPUS_URL = "demo:corpus/"


def corpus_stem(url: str) -> str | None:
    """The corpus file stem of a demo-corpus URL (current or legacy form), else None."""
    for prefix in (DEMO_CORPUS_URL, LEGACY_CORPUS_URL):
        if url.startswith(prefix):
            return url[len(prefix) :]
    return None


DEMO_TITLE_PREFIX = "[데모] "


@dataclass(frozen=True)
class CorpusMeta:
    """Offline stand-in for notice metadata of a demo corpus file (dates only, no URL)."""

    posted_at: str | None = None
    deadline: str | None = None
    notice_id: int | None = None


CORPUS_META: dict[str, CorpusMeta] = {
    "01_course_registration": CorpusMeta("2026-11-15"),
    "02_scholarship": CorpusMeta("2026-11-20", "2026-12-16", 5501),
    "06_dormitory": CorpusMeta("2026-11-25", "2026-12-20", 5503),
}


def corpus_title(path: Path, text: str) -> str:
    heading = next((line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#")), path.stem)
    return DEMO_TITLE_PREFIX + heading.split(":", 1)[-1].strip()


@dataclass(frozen=True)
class Doc:
    doc_id: str
    kind: str  # corpus | notice
    title: str
    url: str
    text: str
    posted_at: str | None = None
    deadline: str | None = None
    notice_id: int | None = None

    @property
    def content_hash(self) -> str:
        raw = json.dumps([self.title, self.url, self.text, self.posted_at, self.deadline], ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def render_corpus(text: str, deadline: str | None) -> str:
    """Fill a corpus file's `{deadline}` slot ("12월 16일") so the text states the deadline it is filed under."""
    if "{deadline}" not in text:
        return text
    if not deadline:
        # No deadline known: drop the sentence that would state one rather than invent it.
        return re.sub(r"[^.\n]*\{deadline\}[^.\n]*\.\s*", "", text)
    year, month, day = (int(part) for part in deadline.split("-"))
    return text.replace("{deadline}", f"{month}월 {day}일")


def collect_documents(corpus_dir: Path, notice_store) -> list[Doc]:
    docs: list[Doc] = []
    for path in sorted(Path(corpus_dir).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta = CORPUS_META.get(path.stem, CorpusMeta())
        docs.append(
            Doc(
                f"corpus:{path.stem}",
                "corpus",
                corpus_title(path, text),
                f"{DEMO_CORPUS_URL}{path.stem}",
                render_corpus(text, meta.deadline),
                meta.posted_at,
                meta.deadline,
                meta.notice_id,
            )
        )
    if notice_store is not None and notice_store.available():
        for n in notice_store.recent(limit=5000):
            parts = [n.title, f"게시일 {n.posted_at}"]
            if n.deadline:
                parts.append(f"마감일 {n.deadline}")
            if n.excerpt:
                parts.append(n.excerpt)
            notice_id = getattr(n, "briefing_id", n.id)
            docs.append(
                Doc(f"notice:{n.id}", "notice", n.title, n.url, "\n".join(parts), n.posted_at, n.deadline, notice_id)
            )
    return docs


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Offline, deterministic: hashed character 2/3-grams (works without word segmentation for Korean)."""

    name = "offline-hash-v1"
    dim = 1024

    def _vector(self, text: str) -> list[float]:
        compact = re.sub(r"[^0-9a-z가-힣]", "", text.casefold())
        counts = [0.0] * self.dim
        for n in (2, 3):
            for i in range(len(compact) - n + 1):
                counts[zlib.crc32(compact[i : i + n].encode("utf-8")) % self.dim] += 1.0
        weighted = [math.sqrt(c) for c in counts]
        norm = math.sqrt(sum(x * x for x in weighted)) or 1.0
        return [x / norm for x in weighted]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


@dataclass(frozen=True)
class ReindexStats:
    added: int
    updated: int
    removed: int
    unchanged: int
    embedder: str
    total: int


class KnowledgeIndex:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS docs (doc_id TEXT PRIMARY KEY, kind TEXT, title TEXT, url TEXT, text TEXT,"
                " posted_at TEXT, deadline TEXT, notice_id INTEGER, hash TEXT, embedder TEXT, vector TEXT)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")

    def _db(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path)

    def __len__(self) -> int:
        with self._db() as db:
            return int(db.execute("SELECT COUNT(*) FROM docs").fetchone()[0])

    def embedder_name(self) -> str | None:
        with self._db() as db:
            row = db.execute("SELECT value FROM meta WHERE key='embedder'").fetchone()
        return row[0] if row else None

    def search(self, query: str, embedder: Embedder, k: int = 3) -> list[tuple[Doc, float]]:
        [query_vector] = embedder.embed([query])
        with self._db() as db:
            rows = db.execute(
                "SELECT doc_id, kind, title, url, text, posted_at, deadline, notice_id, vector FROM docs WHERE embedder=?",
                (embedder.name,),
            ).fetchall()
        scored = [(Doc(*row[:8]), cosine(query_vector, json.loads(row[8]))) for row in rows]
        scored.sort(key=lambda item: (-item[1], item[0].doc_id))
        return scored[:k]


def reindex(index: KnowledgeIndex, docs: list[Doc], embedder: Embedder) -> ReindexStats:
    with index._db() as db:
        existing = {row[0]: (row[1], row[2]) for row in db.execute("SELECT doc_id, hash, embedder FROM docs")}
    wanted = {doc.doc_id: doc for doc in docs}
    changed = [d for d in docs if existing.get(d.doc_id) != (d.content_hash, embedder.name)]
    vectors = embedder.embed([f"{d.title}\n{d.text}" for d in changed]) if changed else []
    removed = [doc_id for doc_id in existing if doc_id not in wanted]
    with index._db() as db:
        for doc, vector in zip(changed, vectors, strict=True):
            db.execute(
                "INSERT OR REPLACE INTO docs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    doc.doc_id,
                    doc.kind,
                    doc.title,
                    doc.url,
                    doc.text,
                    doc.posted_at,
                    doc.deadline,
                    doc.notice_id,
                    doc.content_hash,
                    embedder.name,
                    json.dumps([round(x, 6) for x in vector]),
                ),
            )
        db.executemany("DELETE FROM docs WHERE doc_id=?", [(doc_id,) for doc_id in removed])
        db.execute("INSERT OR REPLACE INTO meta VALUES ('embedder', ?)", (embedder.name,))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('reindexed_at', ?)", (datetime.now(timezone.utc).isoformat(),))
    added = sum(1 for d in changed if d.doc_id not in existing)
    return ReindexStats(
        added=added,
        updated=len(changed) - added,
        removed=len(removed),
        unchanged=len(docs) - len(changed),
        embedder=embedder.name,
        total=len(docs),
    )


def index_path() -> Path:
    return Path(os.getenv("CP_AGENT_INDEX") or _BACKEND / ".agent_index.sqlite")


def default_embedder() -> Embedder:
    from .openai_client import OpenAIEmbedder, paid_enabled

    return OpenAIEmbedder() if paid_enabled() else HashingEmbedder()


def reindex_default(embedder: Embedder | None = None) -> ReindexStats:
    """Rebuild the configured index from the corpus and the notice DB. Call after every crawl."""
    from app.features.notices import NoticeStore

    return reindex(
        KnowledgeIndex(index_path()), collect_documents(CORPUS, NoticeStore()), embedder or default_embedder()
    )


_FRESH: dict[str, tuple] = {}  # index path -> (day, notices DB mtime) of the last refresh in this process


def _freshness() -> tuple:
    from app.fakes.state import today
    from app.features.notices.repo import default_path

    notices = default_path()
    return (today().isoformat(), notices.stat().st_mtime if notices.is_file() else None)


def ready_index(embedder: Embedder) -> KnowledgeIndex:
    """The configured index, built on first use or when the embedder changed, and refreshed once per process when the
    day or the notices DB changes: notice deadlines are re-read for today (#1), so a stored index must not keep old
    dates. Unchanged documents keep their vectors (content hash), so a refresh embeds only what changed."""
    path = index_path()
    index = KnowledgeIndex(path)
    stamp = _freshness()
    if len(index) == 0 or index.embedder_name() != embedder.name or _FRESH.get(str(path)) != stamp:
        reindex_default(embedder)
        _FRESH[str(path)] = stamp
    return index


if __name__ == "__main__":  # python -m app.agent.core.index
    print(reindex_default())
