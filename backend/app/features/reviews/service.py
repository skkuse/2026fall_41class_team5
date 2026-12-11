"""Read-only, RULE-BASED review summaries (FR-F5-10). No LLM, no network, no raw review text.

Source = `review_stats.json` (aggregates built offline by tools/ingest/review_stats.py from reviews.db;
it carries counts, mean rating and keyword-mention frequencies only). This module deliberately never
opens reviews.db: the raw text must not reach the app. Lecture join key = catalog `lecture_id`.
Keyword mentions measure how often a topic is mentioned, not sentiment, so wording stays neutral.
Missing/corrupt file -> every call returns None (callers show a synthetic/demo label).

AI summaries (stage 3): `review_summaries.json` is written OFFLINE by `summarizer.py` (the only code that reads
reviews.db, never at request time). An AI entry is shown only while its review count still equals the stats and
its tone does not contradict the mean rating; otherwise the rule-based summary below is used.
"""

import csv
import json
import os
from functools import lru_cache
from pathlib import Path

from app.contracts.timetable import ReviewSummary

MIN_REVIEWS = 3  # below this: "후기 부족", no pros/cons/workload
LOW_SAMPLE = 5
AI_PREFIX = "AI 요약 · "  # the UI keys the "AI 요약 · 후기 N개" chip on this prefix (ReviewSummary has no source field)
DEFAULT_JOIN_TIERS = frozenset({"exact_section"})
_ROOT = Path(__file__).resolve().parents[4]
_SHARE_HIGH = 0.15
_WORKLOAD_KEYS = ("assignment", "team_project", "exam", "quiz", "presentation")


def private_dir() -> Path:
    return Path(os.getenv("CP_PRIVATE_DATA") or _ROOT / "private_data")


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict[str, dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        lectures = data["lectures"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    out: dict[str, dict] = {}
    for row in lectures.values() if isinstance(lectures, dict) else ():
        if isinstance(row, dict) and row.get("catalog_lecture_id") is not None:
            out[str(row["catalog_lecture_id"])] = row
    return out


@lru_cache(maxsize=4)
def _load_ai(path: str, mtime: float) -> dict[str, dict]:
    try:
        lectures = json.loads(Path(path).read_text(encoding="utf-8"))["lectures"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {str(k): v for k, v in lectures.items() if isinstance(v, dict)} if isinstance(lectures, dict) else {}


@lru_cache(maxsize=2)
def _load_map(path: str, mtime: float) -> dict[str, str]:
    """'SWE3002-41' -> Everytime lecture id, from the review collection (each review page names its sections)."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return {
                r["code"].strip(): r["lecture_id"].strip()
                for r in csv.DictReader(f)
                if r.get("code") and r.get("lecture_id")
            }
    except (OSError, KeyError, csv.Error):
        return {}


def lecture_for_section(course_code: str | None, section: str | None) -> str | None:
    """Lecture id for a catalog section that has none (e.g. a catalog from the school site, not Everytime)."""
    if not course_code:
        return None
    path = private_dir() / "review_lecture_map.csv"
    if not path.is_file():
        return None
    return _load_map(str(path), path.stat().st_mtime).get(f"{course_code}-{section or ''}".rstrip("-"))


def _ai() -> dict[str, dict]:
    path = private_dir() / "review_summaries.json"
    return _load_ai(str(path), path.stat().st_mtime) if path.is_file() else {}


def _stats() -> dict[str, dict]:
    path = private_dir() / "review_stats.json"
    return _load(str(path), path.stat().st_mtime) if path.is_file() else {}


def _allowed_join_tiers() -> frozenset[str]:
    raw = os.getenv("CP_REVIEW_JOIN_TIERS", "exact_section")
    return frozenset(x.strip() for x in raw.split(",") if x.strip()) or DEFAULT_JOIN_TIERS


def _join_tier(row: dict) -> str:
    explicit = row.get("review_join_tier")
    if explicit:
        return str(explicit)
    # Backward-compatible stats exports: only an unqualified exact catalog ID
    # is safe to consume; uncertain confidence is excluded.
    confidence = row.get("mapping_confidence")
    # Synthetic fixtures predate the sidecar and have no mapping fields; they
    # remain explicitly test/demo data. Real exports always carry confidence.
    return "exact_section" if confidence is None or confidence == 1.0 else "unresolvable"


def reset_cache() -> None:
    _load.cache_clear()
    _load_ai.cache_clear()
    _load_map.cache_clear()


def available() -> bool:
    return bool(_stats())


def stats_for(lecture_id: str | None) -> dict | None:
    """Aggregates for one catalog lecture (counts/means/shares only) or None."""
    row = _stats().get(str(lecture_id)) if lecture_id else None
    return row if row and _join_tier(row) in _allowed_join_tiers() else None


def _share(row: dict, key: str) -> float:
    n = row.get("review_count") or 0
    return (row.get("keyword_mentions", {}).get(key, 0) / n) if n else 0.0


METRICS_MARK = "지표:"  # the UI reads "지표: 별점 4.3/5 · 과제 40% · 팀플 10% · 시험 60%" (no contract field yet)
_METRIC_KEYS = (("assignment", "과제"), ("team_project", "팀플"), ("exam", "시험"))


def metrics(row: dict) -> str:
    """Card indicators from the review statistics: mean rating and the share of reviews mentioning each load."""
    parts = []
    mean = row.get("mean_rating")
    if mean is not None:
        parts.append(f"별점 {mean:.1f}/5")
    parts += [f"{label} {round(_share(row, key) * 100)}%" for key, label in _METRIC_KEYS]
    return f"{METRICS_MARK} " + " · ".join(parts)


def _workload(row: dict) -> str:
    heavy = sum(_share(row, k) for k in _WORKLOAD_KEYS)
    level = "높음" if heavy >= 0.8 else "보통" if heavy >= 0.35 else "낮음"
    return f"{level} (과제·팀플·시험 등 언급 빈도 기준) · {metrics(row)}"


def _pros_cons(row: dict) -> tuple[list[str], list[str]]:
    pros: list[str] = []
    cons: list[str] = []
    mean = row.get("mean_rating")
    if mean is not None and mean >= 4.0:
        pros.append(f"평균 별점이 높아요 ({mean:.1f}/5)")
    if mean is not None and mean < 3.0:
        cons.append(f"평균 별점이 낮아요 ({mean:.1f}/5)")
    for key, text in (
        ("grade_generous", "학점이 후하다는 언급이 많아요"),
        ("recommend", "추천한다는 언급이 많아요"),
        ("practice_lab", "실습 언급이 많아요"),
    ):
        if _share(row, key) >= _SHARE_HIGH:
            pros.append(text)
    for key, text in (
        ("assignment", "과제 언급이 많아요"),
        ("team_project", "팀플 언급이 많아요"),
        ("exam", "시험 언급이 많아요"),
        ("grade_strict", "학점이 짜다는 언급이 많아요"),
        ("not_recommend", "비추천 언급이 많아요"),
    ):
        if _share(row, key) >= _SHARE_HIGH:
            cons.append(text)
    return pros[:3], cons[:3]


def _ai_summary(lecture_id: str, row: dict, n: int) -> ReviewSummary | None:
    entry = _ai().get(str(lecture_id))
    if not entry or entry.get("review_count") != n:
        return None  # stale: stats changed since the batch ran
    mean, tone = row.get("mean_rating"), entry.get("tone")
    if mean is not None and ((mean >= 4.0 and tone == "negative") or (mean < 3.0 and tone == "positive")):
        return None
    try:
        return ReviewSummary(
            summary=f"{AI_PREFIX}{entry['summary']}",
            pros=list(entry.get("pros") or [])[:3],
            cons=list(entry.get("cons") or [])[:3],
            workload=f"{entry['workload']} · {metrics(row)}" if entry.get("workload") else _workload(row),
            reviewCount=n,
        )
    except (KeyError, TypeError, ValueError):
        return None


def summarize(lecture_id: str | None) -> ReviewSummary | None:
    row = stats_for(lecture_id)
    if row is None:
        return None
    n = int(row.get("review_count") or 0)
    if n >= MIN_REVIEWS:
        ai = _ai_summary(str(lecture_id), row, n)
        if ai is not None:
            return ai
    if n < MIN_REVIEWS:
        return ReviewSummary(
            summary=f"후기 부족 (후기 {n}개) · 규칙 기반 요약을 만들 수 없어요",
            pros=[], cons=[], workload="데이터 부족", reviewCount=n,
        )  # fmt: skip
    pros, cons = _pros_cons(row)
    mean = row.get("mean_rating")
    parts = [f"후기 {n}개로 만든 규칙 기반 요약 (실제 후기 아님)"]
    if mean is not None:
        parts.append(f"평균 별점 {mean:.1f}/5")
    if n < LOW_SAMPLE:
        parts.append("표본이 적어요")
    return ReviewSummary(summary=" · ".join(parts), pros=pros, cons=cons, workload=_workload(row), reviewCount=n)
