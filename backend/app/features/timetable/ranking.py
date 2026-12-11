"""Course relevance (FR-F5-03, rule-based, deterministic; CON-005).

Tiers: home = the student's own department (code prefix dominant in the department's category),
ge = general education (GED/GEL/GEC), cross = listed under the department but owned by another
department. Graduate-level codes (first digit >= 5) are not candidates. Interest-topic matches count
fully for home/ge courses and only weakly for cross courses, so an unrelated department's course
cannot outrank the student's own department or a matching general-education course.
"""

import re
from collections import Counter
from collections.abc import Iterable

from app.features.reviews import service as reviews

from .models import Course

# General education = "GE*" codes except GER* (a department's own language-education major, seen in the
# 2026-2 catalog as GER3039/3041; those are NOT 교양).
_GE = re.compile(r"^GE(?!R)[A-Z]")
_CODE = re.compile(r"^([A-Z]+)(\d)")
_SPECIAL = ("특강", "특론", "세미나", "도전학기", "연구방법론")
_TIER_RANK = {"home": 20, "ge": 8, "cross": 0}
_INTEREST_WEIGHT = {"home": 10, "ge": 10, "cross": 3}
MIN_REVIEWS_FOR_BOOST = reviews.MIN_REVIEWS


def is_general_education(code: str) -> bool:
    return bool(_GE.match(code))


def is_graduate(code: str) -> bool:
    m = _CODE.match(code)
    return bool(m) and int(m.group(2)) >= 5


def home_prefixes(codes: Iterable[str]) -> frozenset[str]:
    """Prefixes that make up >= 25% of the department's own (undergraduate, non-GE) courses."""
    counts = Counter(m.group(1) for c in codes if (m := _CODE.match(c)) and not is_general_education(c))
    total = sum(counts.values())
    return frozenset(p for p, n in counts.items() if total and n / total >= 0.25)


def tier_of(code: str, prefixes: frozenset[str]) -> str:
    if is_general_education(code):
        return "ge"
    m = _CODE.match(code)
    return "home" if m and m.group(1) in prefixes else "cross"


def review_boost(lecture_id: str | None) -> int:
    """-3..+4 from rating, only with enough reviews (stats are aggregates, never text)."""
    row = reviews.stats_for(lecture_id)
    if not row or (row.get("review_count") or 0) < MIN_REVIEWS_FOR_BOOST or row.get("mean_rating") is None:
        return 0
    return max(-3, min(3, round((row["mean_rating"] - 3.5) * 2))) + (1 if row["review_count"] >= 20 else 0)


def static_rank(name: str, tier: str, lecture_id: str | None) -> int:
    penalty = -6 if any(w in name for w in _SPECIAL) else 0
    return _TIER_RANK[tier] + penalty + review_boost(lecture_id)


def relevance(course: Course, interests: Iterable[str]) -> int:
    matches = sum(topic in set(interests) for topic in course.topics)
    return _INTEREST_WEIGHT.get(course.tier, 10) * matches + course.rank


def rank_courses(courses: Iterable[Course], interests: Iterable[str], limit: int | None = None) -> list[Course]:
    wanted = tuple(interests)
    ordered = sorted(courses, key=lambda c: (-relevance(c, wanted), c.code, c.section, c.course_id))
    return ordered[:limit] if limit else ordered
