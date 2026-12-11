"""Club booklet data (2026 동아리 홍보책자, 양 캠퍼스 동아리연합회) and the rules that search it. No LLM here.

Source: `CP_CLUBS_JSON` if set, else the committed booklet extract `backend/config/activities/skku-clubs-2026.json`
(P4; no contacts), else the private `<repo>/private_data/clubs/clubs.json`. Bad records
are skipped and counted; a missing or unreadable file gives `ClubData(error=...)` so the flow can say "held".
Recruitment in the booklet is "unknown" for every club; recruiting is decided only from confirmed notices.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

HUMANITIES, NATURAL, BOTH = "인문사회과학캠퍼스", "자연과학캠퍼스", "양 캠퍼스"
CAMPUSES = (HUMANITIES, NATURAL, BOTH)
CATEGORIES = (
    "연행예술분과",
    "기악예술분과",
    "문화창작분과",
    "취미교양분과",
    "스포츠분과",
    "종교분과",
    "학술사회분과",
    "봉사분과",
    "과학기술분과",
)
REQUIRED_FIELDS = "name, campus, category[], summary, activities[], public_url[], source_page[]"
ANY_CAMPUS = "any"

_CAMPUS_WORDS = (
    (HUMANITIES, ("인사캠", "인문사회", "인문캠", "명륜", "서울캠")),
    (NATURAL, ("자과캠", "자연과학", "자연캠", "율전", "수원캠")),
    (ANY_CAMPUS, ("양 캠", "양캠", "두 캠", "캠퍼스 상관", "상관없", "아무 캠", "둘 다")),
)


@dataclass(frozen=True)
class Interest:
    """One interest the student named: activity words to find in the club text, and its booklet category."""

    word: str
    terms: tuple[str, ...]
    category: str | None


def _i(word: str, terms: tuple[str, ...] | None, category: str | None, *aliases: str) -> list[tuple[str, Interest]]:
    interest = Interest(word, terms if terms is not None else (word,), category)
    return [(w, interest) for w in (word, *aliases)]


# word in the question -> Interest. Specific activities first; broad words (운동, 음악) carry only a category.
_INTERESTS: list[tuple[str, Interest]] = [
    *_i("농구", None, "스포츠분과"),
    *_i("축구", None, "스포츠분과", "풋살"),
    *_i("야구", None, "스포츠분과"),
    *_i("테니스", None, "스포츠분과"),
    *_i("배드민턴", None, "스포츠분과"),
    *_i("탁구", None, "스포츠분과"),
    *_i("러닝", ("러닝", "달리기", "마라톤"), "스포츠분과", "달리기", "마라톤"),
    *_i("태권도", None, "스포츠분과"),
    *_i("검도", None, "스포츠분과"),
    *_i("펜싱", None, "스포츠분과"),
    *_i("주짓수", None, "스포츠분과"),
    *_i("스노보드", ("스노보드", "스키"), "스포츠분과", "스키"),
    *_i("아이스하키", None, "스포츠분과"),
    *_i("헬스", ("피트니스", "헬스", "웨이트"), "스포츠분과", "피트니스", "웨이트"),
    *_i("운동", (), "스포츠분과", "스포츠", "체육"),
    *_i("밴드", None, "기악예술분과"),
    *_i("음악", (), "기악예술분과", "악기", "연주"),
    *_i("합창", ("합창", "노래"), None, "노래", "보컬"),
    *_i("댄스", ("댄스", "춤"), "연행예술분과", "춤"),
    *_i("연극", ("연극", "뮤지컬"), "연행예술분과", "뮤지컬"),
    *_i("공연", (), "연행예술분과"),
    *_i("사진", None, "문화창작분과"),
    *_i("영상", ("영상", "영화"), "문화창작분과", "영화"),
    *_i("문학", ("문학", "글쓰기"), "문화창작분과", "글쓰기"),
    *_i("그림", ("그림", "만화", "미술"), "문화창작분과", "만화", "미술"),
    *_i("창작", (), "문화창작분과"),
    *_i("취미", (), "취미교양분과", "교양"),
    *_i("보드게임", None, "취미교양분과"),
    *_i("봉사", (), "봉사분과"),
    *_i("종교", (), "종교분과", "기독", "불교", "천주교", "가톨릭"),
    *_i("학술", (), "학술사회분과", "토론", "시사"),
    *_i("경제", ("경제", "투자", "금융"), "학술사회분과", "투자", "금융"),
    *_i("과학", (), "과학기술분과", "기술"),
    *_i(
        "코딩",
        ("코딩", "프로그래밍", "개발", "해커톤", "소프트웨어", "프로젝트", "앱", "웹"),
        "과학기술분과",
        "프로그래밍",
        "개발",
        "해커톤",
    ),
    *_i("로봇", None, "과학기술분과"),
]
_INTERESTS.sort(key=lambda pair: -len(pair[0]))  # "아이스하키" before shorter words
_BY_CATEGORY = {c: Interest(c.removesuffix("분과"), (), c) for c in CATEGORIES}


@dataclass(frozen=True)
class Club:
    name: str
    campus: str
    categories: tuple[str, ...]
    summary: str
    activities: tuple[str, ...]
    public_urls: tuple[str, ...]
    pages: tuple[int, ...]

    @property
    def key(self) -> str:
        return f"{self.name}|{self.campus}"

    def on_campus(self, campus: str) -> bool:
        return campus == ANY_CAMPUS or self.campus in (campus, BOTH)


@dataclass
class ClubData:
    clubs: list[Club] = field(default_factory=list)
    skipped: int = 0
    error: str | None = None  # set when the file is missing or unreadable

    def by_key(self, key: str) -> Club | None:
        return next((c for c in self.clubs if c.key == key), None)


COMMITTED = Path(__file__).resolve().parents[4] / "config" / "activities" / "skku-clubs-2026.json"


def default_path() -> Path:
    env = os.getenv("CP_CLUBS_JSON")
    if env:
        return Path(env)
    if COMMITTED.is_file():
        return COMMITTED
    return Path(__file__).resolve().parents[5] / "private_data" / "clubs" / "clubs.json"


_P4_CAMPUS = {"humanities": HUMANITIES, "natural": NATURAL, "both": BOTH}
_HANDLE = re.compile(r"^@?([A-Za-z0-9._]{1,30})$")


def _from_booklet_extract(raw: dict) -> list[object]:
    """P4's committed format -> this module's record shape (same validation as the private file)."""
    divisions = raw.get("divisionNames") or {}
    out: list[object] = []
    for c in raw.get("clubs") or []:
        if not isinstance(c, dict):
            out.append(None)
            continue
        aff = [a for a in c.get("affiliations") or [] if isinstance(a, dict)]
        campuses = {a.get("campus") for a in aff}
        campus = "both" if "both" in campuses or {"humanities", "natural"} <= campuses else next(iter(campuses), None)
        handles = [
            m.group(1)
            for ch in c.get("officialChannels") or []
            if isinstance(ch, dict)
            and ch.get("platform") == "instagram"
            and (m := _HANDLE.match(ch.get("reference") or ""))
        ]
        pages = sorted({p for a in aff for p in ((a.get("sourcePages") or {}).get("detail"),) if isinstance(p, int)})
        schedule = c.get("activitySchedule")
        out.append(
            {
                "name": c.get("name"),
                "campus": _P4_CAMPUS.get(campus),
                "category": list(dict.fromkeys(divisions.get(a.get("division"), "") for a in aff)),
                "summary": c.get("description") or "",
                "activities": [f"활동 일정(책자): {schedule}"] if isinstance(schedule, str) and schedule else [],
                "public_url": [f"https://www.instagram.com/{h}/" for h in handles],
                "source_page": pages,
            }
        )
    return out


def _strings(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    return tuple(v.strip() for v in value if v.strip())


def _club(rec: object) -> Club | None:
    if not isinstance(rec, dict):
        return None
    name, campus, summary = rec.get("name"), rec.get("campus"), rec.get("summary")
    cats, acts, urls = _strings(rec.get("category")), _strings(rec.get("activities")), _strings(rec.get("public_url"))
    pages = rec.get("source_page")
    if not (isinstance(name, str) and name.strip() and campus in CAMPUSES and isinstance(summary, str)):
        return None
    if cats is None or acts is None or urls is None or not cats or any(c not in CATEGORIES for c in cats):
        return None
    if not isinstance(pages, list) or not pages or not all(isinstance(p, int) and p > 0 for p in pages):
        return None
    urls = tuple(u for u in urls if re.match(r"https://(www\.)?instagram\.com/", u))  # public SNS only
    return Club(name.strip(), campus, cats, summary.strip(), acts, urls, tuple(pages))


def load(path: str | Path | None = None) -> ClubData:
    p = Path(path) if path else default_path()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ClubData(error="missing")
    except (OSError, ValueError):
        return ClubData(error="unreadable")
    if isinstance(raw, dict) and "clubs" in raw:
        raw = _from_booklet_extract(raw)
    if not isinstance(raw, list):
        return ClubData(error="unreadable")
    clubs = [c for c in (_club(r) for r in raw) if c]
    return ClubData(clubs, len(raw) - len(clubs), None if clubs else "empty")


def parse_campus(text: str) -> str | None:
    for campus, words in _CAMPUS_WORDS:
        if any(w in text for w in words):
            return campus
    return None


def parse_interests(text: str) -> list[Interest]:
    found: list[Interest] = []
    rest = text
    for _, words in _CAMPUS_WORDS:  # "인문사회과학캠퍼스" must not read as 학술/과학
        for w in words:
            rest = rest.replace(w, " ")
    rest = re.sub(r"\S*캠퍼스", " ", rest)
    for cat, interest in _BY_CATEGORY.items():
        if cat in rest:
            found.append(interest)
            rest = rest.replace(cat, " ")
    for word, interest in _INTERESTS:
        if word in rest and interest not in found:
            found.append(interest)
            rest = rest.replace(word, " ")
    return found


def interest_for_category(category: str) -> Interest | None:
    return _BY_CATEGORY.get(category)


@dataclass(frozen=True)
class Match:
    club: Club
    score: int
    reason: str


def _reason(club: Club, interests: list[Interest]) -> tuple[int, str]:
    acts = " ".join(club.activities)
    text = f"{club.name} {club.summary}"
    best, why = 0, ""
    for it in sorted(interests, key=lambda i: bool(i.terms)):  # a broad word (운동) explains a category match
        hit_act = next((t for t in it.terms if t in acts), None)
        hit_text = None if hit_act else next((t for t in it.terms if t in text), None)
        if hit_act and best < 3:
            best, why = 3, f"활동에 '{hit_act}' 포함"
        elif hit_text and best < 2:
            best, why = 2, f"소개에 '{hit_text}' 포함"
        elif it.category and it.category in club.categories and best < 1:
            best, why = 1, f"같은 {it.category} (소개에 '{it.word}' 언급은 없음)"
    return best, why


def search(data: ClubData, campus: str, interests: list[Interest]) -> list[Match]:
    """Rule ranking: activity keyword (3) > summary/name keyword (2) > category (1); then booklet order."""
    out = []
    for i, club in enumerate(data.clubs):
        if not club.on_campus(campus):
            continue
        score, why = _reason(club, interests)
        if score:
            out.append((-score, i, Match(club, score, why)))
    ranked = [m for *_, m in sorted(out, key=lambda t: (t[0], t[1]))]
    # a specific activity ("개발") with direct hits: category-only neighbours (천체관측) are not padding
    if interests and all(i.terms for i in interests) and any(m.score >= 2 for m in ranked):
        ranked = [m for m in ranked if m.score >= 2]
    return ranked


def nearby_categories(data: ClubData, campus: str, limit: int = 4) -> list[str]:
    counts: dict[str, int] = {}
    for club in data.clubs:
        if club.on_campus(campus):
            for c in club.categories:
                counts[c] = counts.get(c, 0) + 1
    return [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])][:limit]
