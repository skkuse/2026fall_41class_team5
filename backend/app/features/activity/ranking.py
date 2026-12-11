"""Activity ranking (CON-005: pure rules, no LLM). Weights live in config/weights/preference.yaml (`ranking:`);
numbers come from the development plan, see docs/audit/personalization.md "Weights provenance":
club = .40 division + .30 interest + .10 imminence + .10 campus + .10 trend
non-club = .50 interest + .30 imminence + .20 trend
All components are in [0, 1]. The reason text is derived from the same components that produced the score (`explain`).
"""

import json
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache
from pathlib import Path

from app.shared import preference_store


def _cfg() -> dict:
    return preference_store.config()["ranking"]


DIVISION_LABEL = {
    "performing_arts": "공연예술", "instrumental": "연주", "culture_creation": "문화창작", "hobby": "취미",
    "sports": "체육", "religion": "종교", "academic_social": "학술·사회", "volunteer": "봉사", "science_tech": "과학기술",
}  # fmt: skip


@cache
def _club_reason_labels() -> tuple[dict[str, str], dict[str, str]]:
    backend = Path(__file__).resolve().parents[3]
    options = json.loads((backend.parent / "contracts/onboarding-options.json").read_text(encoding="utf-8"))
    # Prefer the interest label when a code occurs in more than one onboarding group.
    tags = {option["id"]: option["label"] for group in ("goals", "hobbies", "interests") for option in options[group]}
    divisions = json.loads((backend / "config/activities/skku-clubs-2026.json").read_text(encoding="utf-8"))
    return divisions["divisionNames"], tags


def _real_club_reason(options: list[tuple[float, str, str]], division: str | None, tag: str | None) -> str:
    divisions, tags = _club_reason_labels()
    labels = {"campus": "내 캠퍼스 소속"}
    if division and division in divisions:
        labels["division"] = f"관심 분과({divisions[division]}) 일치"
    if tag and tag in tags:
        labels["interest"] = f"{tags[tag]} 선호 반영"
    ranked = sorted(options, key=lambda option: option[0], reverse=True)
    reasons = [labels[key] for _, key, _ in ranked if key in labels]
    return " · ".join(reasons[:2]) or "동아리 정보를 확인해 보세요"


@dataclass(frozen=True)
class Candidate:
    id: int
    name: str
    category: str
    division: str | None
    campus: str
    tags: list[str]
    recruit_start: str | None
    recruit_end: str | None
    trend: float | None
    needs_check: bool
    affiliations: tuple[tuple[str, str], ...] = ()
    recruitment_status: str | None = None


@dataclass
class UserContext:
    divisions: set[str]
    campus: str | None
    weights: dict[str, float]
    feedback: dict[int, set[str]] = field(default_factory=dict)


def _days_left(a: Candidate, today: date) -> int | None:
    return None if a.recruit_end is None else (date.fromisoformat(a.recruit_end) - today).days


def excluded(a: Candidate, u: UserContext, today: date) -> bool:
    left = _days_left(a, today)
    if left is not None and left < 0:
        return True
    if u.feedback.get(a.id, set()) & {"not_interested", "participate"}:
        return True
    limit = preference_store.config()["block_threshold"]
    return any(u.weights.get(f"tag:{t}", 0.0) <= limit for t in a.tags)


def _liked_tag(a: Candidate, u: UserContext) -> tuple[str | None, float | None]:
    """The tag with the highest preference weight (plan: max over the activity's tags), or (None, None)."""
    known = [(u.weights[f"tag:{t}"], t) for t in a.tags if f"tag:{t}" in u.weights]
    if not known:
        return None, None
    w, tag = max(known, key=lambda x: x[0])
    return tag, w


def _interest(a: Candidate, u: UserContext) -> float:
    _, w = _liked_tag(a, u)
    return _cfg()["interest_neutral"] if w is None else (max(-1.0, min(1.0, w)) + 1) / 2


def _imminence(a: Candidate, today: date) -> float | None:
    c = _cfg()["imminence"]
    left = _days_left(a, today)
    if a.recruitment_status == "unknown":
        return None
    if left is None:
        if a.recruitment_status not in (None, "rolling"):
            return None
        return c["always_open"]  # no deadline ("상시 모집"): never urgent, never dropped
    if left > c["window_days"]:
        return c["far"]
    return 1 - left / c["window_days"]


def _campus(a: Candidate, u: UserContext) -> float:
    if u.campus is None:
        return _cfg()["campus_unknown"]
    return 1.0 if a.campus in ("both", u.campus) else 0.0


def _division(a: Candidate, u: UserContext) -> float:
    if a.recruitment_status is not None and a.division not in u.divisions:
        return 0.0
    return 1.0 if a.division and u.weights.get(f"division:{a.division}", 0.0) > 0 else 0.0


@dataclass(frozen=True)
class Explanation:
    parts: dict[str, float]  # each component in [0, 1]
    weighted: dict[str, float]  # weight * component; sums to `score`
    score: float
    reason_key: str
    reason: str


@cache
def _tag_labels() -> dict[str, str]:
    path = Path(__file__).resolve().parents[4] / "contracts" / "onboarding-options.json"
    try:
        return {o["id"]: o["label"] for o in json.loads(path.read_text(encoding="utf-8")).get("interests", [])}
    except (OSError, ValueError, KeyError):
        return {}


_EXTRA_TAGS = {
    "music": "음악", "art": "미술", "contest": "공모전·대회", "reading": "독서", "game": "게임", "cooking": "요리",
    "travel": "여행", "movie": "영화", "certificate": "자격증", "friends": "친목", "language": "어학",
}  # fmt: skip


def _tag_label(tag: str) -> str:
    """Interest code ('friends') -> a Korean label. Every code used in the seed and the club file is mapped; an
    unknown code (synthetic tests) stays as is."""
    return _tag_labels().get(tag) or _EXTRA_TAGS.get(tag) or tag


def _w(a: Candidate) -> dict[str, float]:
    return _cfg()["club" if a.category == "club" else "other"]


def _parts(a: Candidate, u: UserContext, today: date) -> tuple[dict[str, float], dict[str, float]]:
    if a.category == "club":
        parts = {
            "division": _division(a, u),
            "interest": _interest(a, u),
            "imminence": _imminence(a, today),
            "campus": _campus(a, u),
            "trend": a.trend,
        }
    else:
        parts = {"interest": _interest(a, u), "imminence": _imminence(a, today), "trend": a.trend}
    w = _w(a)
    available = {k: value for k, value in parts.items() if value is not None}
    weight_total = sum(w[k] for k in available) if len(available) < len(parts) else 1.0
    return available, {k: w[k] * value / weight_total if weight_total else 0.0 for k, value in available.items()}


def _council_explanation(a: Candidate, u: UserContext) -> Explanation:
    parts = {"campus": _campus(a, u), "interest": _interest(a, u)}
    weights = _cfg()["student_council"]
    weighted = {key: value * weights[key] for key, value in parts.items()}
    reasons = []
    if parts["campus"] == 1.0 and weighted["campus"] > 0:
        reasons.append((weighted["campus"], "campus", "내 캠퍼스 소속"))
    tag, _ = _liked_tag(a, u)
    lift = (parts["interest"] - _cfg()["interest_neutral"]) * weights["interest"]
    if tag is not None and lift > 0:
        reasons.append((lift, "interest", f"{_tag_label(tag)} 선호 반영"))
    reasons.sort(key=lambda reason: reason[0], reverse=True)
    key = reasons[0][1] if reasons else "listed"
    text = " · ".join(reason[2] for reason in reasons[:2]) or "학생회 부서 정보를 확인해 보세요"
    return Explanation(parts, weighted, sum(weighted.values()), key, text)


def explain(a: Candidate, u: UserContext, today: date) -> Explanation:
    """Score breakdown plus the reason. The reason names only a feature that really contributed, and it picks
    the one with the largest weighted contribution among the nameable ones (division match, a liked tag,
    a close deadline, a high trend); interest counts only its lift over the neutral 0.5. Nothing nameable -> neutral wording that claims no personal signal."""
    if a.category == "student_council" and a.recruitment_status == "not_applicable":
        return _council_explanation(a, u)
    a = best_affiliation(a, u, today)
    parts, weighted = _parts(a, u, today)
    rc = _cfg()["reasons"]
    left = _days_left(a, today)
    options: list[tuple[float, str, str]] = []
    if parts.get("division") == 1.0 and a.division:
        options.append(
            (weighted["division"], "division", f"관심 분과({DIVISION_LABEL.get(a.division, a.division)})와 같아요")
        )
    tag, w = _liked_tag(a, u)
    if (
        tag is not None
        and w is not None
        and w >= rc["interest_min_weight"]
        and parts["interest"] > _cfg()["interest_neutral"]
    ):
        excess = (
            (parts["interest"] - _cfg()["interest_neutral"]) * weighted["interest"] / parts["interest"]
        )  # lift over "no preference"
        options.append((excess, "interest", f"관심 있게 본 '{_tag_label(tag)}' 활동이에요"))
    if a.recruitment_status is not None and parts.get("campus") == 1.0:
        options.append((weighted["campus"], "campus", "내 캠퍼스에 소속된 동아리예요"))
    if (
        "imminence" in weighted
        and left is not None
        and 0 <= left <= rc["deadline_max_days"]
        and (a.recruit_start is None or date.fromisoformat(a.recruit_start) <= today)
    ):
        options.append((weighted["imminence"], "imminence", "오늘 마감이에요" if left == 0 else f"모집 마감 D-{left}"))
    if a.trend is not None and a.trend >= rc["trend_min"]:
        options.append((weighted["trend"], "trend", "요즘 인기 있는 활동이에요"))
    options = [option for option in options if option[0] > 0]
    if options:
        _, key, text = max(options, key=lambda o: o[0])  # max() keeps the first of equals: stable order above
    elif a.recruitment_status == "unknown":
        key, text = "unknown", "동아리 모집 일정은 확인이 필요해요"
    elif "imminence" not in weighted or (a.recruit_start and date.fromisoformat(a.recruit_start) > today):
        key, text = "listed", "동아리 정보를 확인해 보세요"
    elif left is None:
        key, text = "always_open", "상시 모집 중이에요"
    else:
        key, text = "open", "모집 중인 활동이에요"
    if a.category == "club" and a.recruitment_status is not None:
        text = _real_club_reason(options, a.division, tag)
    return Explanation(parts, weighted, sum(weighted.values()), key, text)


def score(a: Candidate, u: UserContext, today: date) -> float:
    return explain(a, u, today).score


def reason(a: Candidate, u: UserContext, today: date) -> str:
    """Always non-empty; derived from the scored features (see `explain`)."""
    return explain(a, u, today).reason


def best_affiliation(a: Candidate, u: UserContext, today: date) -> Candidate:
    if not a.affiliations:
        return a
    projections = (replace(a, division=division, campus=campus, affiliations=()) for division, campus in a.affiliations)
    # Source order breaks a tie between affiliations of the same club.
    return max(projections, key=lambda item: score(item, u, today))


def rank(cands: list[Candidate], u: UserContext, today: date, division: str | None = None) -> list[Candidate]:
    kept = []
    for a in cands:
        if excluded(a, u, today):
            continue
        if division is not None:
            if a.affiliations:
                matches = tuple(aff for aff in a.affiliations if aff[0] == division)
                if not matches:
                    continue
                a = replace(a, affiliations=matches)
            elif a.division != division:
                continue
        kept.append(best_affiliation(a, u, today))
    return sorted(kept, key=lambda a: (-score(a, u, today), a.id))
