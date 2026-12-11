"""Pure deterministic ranking functions for Today's Pick."""

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import yaml

_FILE = Path(__file__).resolve().parents[3] / "config" / "weights" / "curation.yaml"


@lru_cache(maxsize=1)
def curation_config() -> dict[str, Any]:
    """config/weights/curation.yaml (provenance of every number: docs/audit/personalization.md)."""
    return yaml.safe_load(_FILE.read_text(encoding="utf-8"))


WEIGHTS = curation_config()["score"]


@dataclass(frozen=True)
class ScoredCandidate:
    briefing_id: int
    score: float
    reason: str


def _imminence(deadline: date | None, today: date) -> float:
    if deadline is None:
        return 0.0
    days = (deadline - today).days
    return max(0.0, min(1.0, 1.0 - max(days, 0) / curation_config()["imminence_window_days"]))


def score_candidate(candidate: dict[str, Any], today: date) -> ScoredCandidate:
    deadline = candidate.get("deadline")
    if isinstance(deadline, str):
        deadline = date.fromisoformat(deadline)
    if not candidate.get("deadline_certain", True):
        deadline = None  # an unconfirmed date neither lifts the rank nor appears as "마감 D-n" (issue #1)
    imminence = _imminence(deadline, today)
    score = (
        WEIGHTS["imminence"] * imminence
        + WEIGHTS["target"] * float(candidate.get("target_score", 0.0))
        + WEIGHTS["interest"] * float(candidate.get("interest_score", 0.0))
        + WEIGHTS["trend"] * float(candidate.get("trend_score", 0.0))
        - WEIGHTS["viewed"] * float(bool(candidate.get("viewed", False)))
    )
    reasons: list[tuple[float, str]] = []
    if deadline is not None:
        days = (deadline - today).days
        reasons.append((WEIGHTS["imminence"] * imminence, f"마감 D-{days}" if days >= 0 else "마감 지남"))
    cfg = curation_config()["reasons"]
    # A feature is named only when it actually lifted the score above neutral; real rows carry their own wording.
    for key, weight, floor, label in (
        ("target_score", "target", cfg["target_min"], candidate.get("target_label") or "내 대상"),
        ("interest_score", "interest", cfg["interest_min"], candidate.get("interest_label") or "관심 주제"),
        ("trend_score", "trend", cfg["trend_min"], candidate.get("trend_label") or "많이 확인함"),
    ):
        value = float(candidate.get(key, 0.0))
        if value >= floor:
            reasons.append((WEIGHTS[weight] * value, str(label)))  # ordered by contribution to the score
    reasons.sort(reverse=True)
    return ScoredCandidate(int(candidate["briefing_id"]), score, " · ".join(label for _, label in reasons[:2]))


def rank_candidates(candidates: Iterable[dict[str, Any]], today: date, limit: int = 10) -> list[ScoredCandidate]:
    active = []
    for candidate in candidates:
        deadline = candidate.get("deadline")
        if isinstance(deadline, str):
            deadline = date.fromisoformat(deadline)
        if deadline is not None and candidate.get("deadline_certain", True) and deadline < today:
            continue  # FR-F3-05; an unconfirmed date cannot prove the notice closed
        active.append((candidate, score_candidate(candidate, today)))
    active.sort(key=lambda item: (not bool(item[0].get("pinned", False)), -item[1].score, item[1].briefing_id))
    return [item[1] for item in active[:limit]]
