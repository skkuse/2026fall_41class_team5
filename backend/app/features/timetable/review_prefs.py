"""Review-aware recommendation (FR-F5-10 x FR-F5-03): "팀플 없는", "과제 적은", "꿀강", "강의평 좋은" ...

The request text is read by rules (and, when a key is configured, by the LLM; see llm_conditions.verify), but a
preference only counts when the text itself mentions its subject, so the LLM cannot invent one. The score comes
from the offline review statistics only (counts / shares / mean rating per lecture; no review text, CON-005).
A course without enough reviews is neutral (0): unknown is neither rewarded nor punished.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.features.reviews import service as reviews

from .models import Course

NOTE_MARK = "(review: prefs)"


@dataclass(frozen=True)
class Pref:
    key: str
    label: str  # shown in notes: "팀플 적은 수업"
    rule: re.Pattern  # the request phrase that asks for it
    subject: re.Pattern  # the text must mention this for an LLM proposal to count
    stat: str | None  # keyword share in review_stats (None = mean rating)
    want_low: bool


_LESS = r".{0,8}(적|없|싫|안\s?하|안\s?했|빼|피하|피해|별로|최소|가벼|부담\s?없)"
PREFS: tuple[Pref, ...] = (
    Pref("no_team", "팀플 적은 수업", re.compile(r"(팀플|조별|팀\s?프로젝트|조모임)" + _LESS),
         re.compile(r"팀플|조별|팀\s?프로젝트|조모임"), "team_project", True),
    Pref("light_assignment", "과제 적은 수업", re.compile(r"(과제|레포트|리포트)" + _LESS),
         re.compile(r"과제|레포트|리포트"), "assignment", True),
    Pref("light_exam", "시험 부담 적은 수업", re.compile(r"(시험|중간고사|기말고사)" + _LESS),
         re.compile(r"시험|중간고사|기말고사"), "exam", True),
    Pref("no_presentation", "발표 적은 수업", re.compile(r"발표" + _LESS), re.compile(r"발표"), "presentation", True),
    Pref("generous_grade", "학점 잘 주는 수업",
         re.compile(r"꿀강|학점.{0,6}(잘|후하|후한|넉넉|잘\s?나)|성적.{0,6}(잘|후하|후한)"),
         re.compile(r"꿀강|학점|성적"), "grade_generous", False),
    Pref("high_rating", "강의평 좋은 수업",
         re.compile(r"(강의평|평점|후기|별점)(이|가)?.{0,6}(좋|높|괜찮)|평이?\s?좋|명강|추천\s?많"),
         re.compile(r"강의평|평점|후기|평가|별점|명강|추천|평이?\s?좋"), None, False),
)  # fmt: skip
BY_KEY = {p.key: p for p in PREFS}


def parse(text: str) -> tuple[str, ...]:
    """Preferences the rules can read from the request (deterministic)."""
    return tuple(p.key for p in PREFS if p.rule.search(text or ""))


def grounded(keys: object, text: str) -> tuple[str, ...]:
    """Keep only known keys whose subject is mentioned in the request (for untrusted LLM proposals)."""
    if not isinstance(keys, list):
        return ()
    return tuple(dict.fromkeys(k for k in keys if k in BY_KEY and BY_KEY[k].subject.search(text or "")))


def _share(row: dict, key: str) -> float:
    shares = row.get("keyword_mention_share") or {}
    if key in shares:
        return float(shares[key])
    n = row.get("review_count") or 0
    return (row.get("keyword_mentions", {}).get(key, 0) / n) if n else 0.0


def _row(course: Course) -> dict | None:
    row = reviews.stats_for(course.lecture_id)
    return row if row and (row.get("review_count") or 0) >= reviews.MIN_REVIEWS else None


def _pref_score(pref: Pref, row: dict) -> int:
    if pref.stat is None:
        mean = row.get("mean_rating")
        return 0 if mean is None else max(-6, min(8, round((mean - 3.5) * 6)))
    share = _share(row, pref.stat)
    if pref.key == "generous_grade":
        diff = share - _share(row, "grade_strict")
        return 6 if diff >= 0.1 else 3 if diff > 0.02 else -4 if diff <= -0.05 else 0
    if share < 0.1:
        return 6
    if share < 0.2:
        return 2
    return -6 if share >= 0.35 else -2


def fit(course: Course, keys: tuple[str, ...]) -> int:
    """Score bonus/penalty for the requested review preferences; 0 without enough reviews."""
    if not keys:
        return 0
    row = _row(course)
    return sum(_pref_score(BY_KEY[k], row) for k in keys if k in BY_KEY) if row else 0


def reason(course: Course, keys: tuple[str, ...]) -> str | None:
    """Short evidence for the course card, e.g. "후기 기준 팀플 언급이 적어요"."""
    row = _row(course) if keys else None
    if row is None:
        return None
    good: list[str] = []
    for key in keys:
        pref = BY_KEY.get(key)
        if pref is None or _pref_score(pref, row) <= 0:
            continue
        if pref.stat is None:
            good.append(f"별점 {row['mean_rating']:.1f}")
        elif pref.key == "generous_grade":
            good.append("학점이 후하다는 언급이 있어요")
        else:
            good.append(f"{pref.label.split()[0]} 언급이 적어요")
    return ("후기 기준 " + ", ".join(good)) if good else None


def note(keys: tuple[str, ...]) -> str | None:
    if not keys:
        return None
    labels = " · ".join(BY_KEY[k].label for k in keys)
    if not reviews.available():
        return f"강의평 조건({labels})은 후기 통계가 없어 반영하지 못했어요. {NOTE_MARK}"
    return f"강의평 조건 반영: {labels} — 수강 후기 통계(언급 비율·별점)로 과목 점수를 매겼어요. {NOTE_MARK}"


def plan_rating(courses: tuple[Course, ...] | list[Course]) -> str | None:
    """'후기 평균 별점 4.1 (후기 있는 3과목)' for the plan reason; None when no course has enough reviews."""
    means = [row["mean_rating"] for c in courses if (row := _row(c)) and row.get("mean_rating") is not None]
    return f"후기 평균 별점 {sum(means) / len(means):.1f} (후기 있는 {len(means)}과목)" if means else None
