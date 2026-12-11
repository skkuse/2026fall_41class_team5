"""Semantic interest search over course names with embeddings (FR-F5-03), keyword topics as fallback.

Course-name vectors are cached in `private_data/course_embeddings.json` (gitignored, keyed by model),
so only new names are embedded. No key / API error -> `match()` returns {} and the caller keeps the
keyword topics from conditions._TOPICS.

Prebuild the cache for the current catalog (optional; the app also fills it lazily):
    cd backend && python -m app.features.timetable.semantic --build
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Iterable
from pathlib import Path

from app.features.reviews.service import private_dir

from . import llm
from .models import Course

TOP_K = 20
THRESHOLD = 0.35  # cosine for text-embedding-3-small; names below this are unrelated in practice
BATCH = 256
SEMANTIC_TOPIC = "semantic"
NOTE = "관심 분야와 의미가 가까운 과목을 임베딩 검색으로 찾았어요. (search: embedding)"


def cache_path() -> Path:
    return private_dir() / "course_embeddings.json"


def _load(model: str) -> dict[str, list[float]]:
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
        vectors = data.get(model, {})
        return vectors if isinstance(vectors, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(model: str, vectors: dict[str, list[float]]) -> None:
    path = cache_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[model] = vectors
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # cache is an optimisation only


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def vectors_for(names: Iterable[str]) -> dict[str, list[float]] | None:
    """Name -> vector, embedding only names missing from the cache. None when embeddings are unavailable."""
    if not llm.available():
        return None
    model = llm.embed_model_name()
    cache = _load(model)
    wanted = list(dict.fromkeys(n for n in names if n))
    missing = [n for n in wanted if n not in cache]
    for i in range(0, len(missing), BATCH):
        chunk = missing[i : i + BATCH]
        vectors = llm.embed(chunk)
        if vectors is None:
            return None
        cache.update(zip(chunk, vectors, strict=True))
    if missing:
        _save(model, cache)
    return {n: cache[n] for n in wanted}


def match(courses: Iterable[Course], query: str, top_k: int = TOP_K, threshold: float = THRESHOLD) -> dict[str, float]:
    """course_id -> similarity for the courses closest to `query`. {} = fall back to keywords."""
    query = query.strip()
    pool = list(courses)
    if not query or not pool:
        return {}
    q = llm.embed([query]) if llm.available() else None
    if not q:
        return {}
    names = vectors_for(c.name for c in pool)
    if names is None:
        return {}
    scored = sorted(((c.course_id, _cosine(q[0], names[c.name])) for c in pool), key=lambda x: -x[1])
    return {cid: round(s, 3) for cid, s in scored[:top_k] if s >= threshold}


def _build() -> int:
    from . import catalog_source

    if not llm.available():
        print("LLM key not configured (CP_ALLOW_PAID_LLM=1 + OPENAI_API_KEY in backend/.env); nothing to do.")
        return 1
    pool = catalog_source.load_pool("소프트웨어학과") if catalog_source.available() else None
    if pool is None:
        print("real catalog not found; nothing to embed.")
        return 1
    names = {c.name for c in pool.courses}
    vectors = vectors_for(names)
    print(f"embedded names: {len(vectors or {})} -> {cache_path()}")
    return 0 if vectors is not None else 1


if __name__ == "__main__":
    sys.exit(_build() if "--build" in sys.argv else 0)
