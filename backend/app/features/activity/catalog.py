"""Broker the official activity catalogs and the existing demo activity seed."""

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import get_args

import yaml

from app.contracts.activity import Campus
from app.contracts.common import ClubDivision
from app.errors import ApiError
from app.features.profile.validation import option_ids

from .ranking import Candidate

_COUNCIL_CAMPUSES = {"humanities": "인문사회과학캠퍼스", "natural": "자연과학캠퍼스"}
_REPLACED_DEMO_CATEGORIES = {"club", "student_council"}

_CONFIG = Path(__file__).resolve().parents[3] / "config" / "activities"
_SEED = _CONFIG / "seed.yaml"
_CLUBS = _CONFIG / "skku-clubs-2026.json"
_COUNCILS = _CONFIG / "skku-student-councils-2026.json"


def _day(today: date, offset: int | None) -> str | None:
    return None if offset is None else (today + timedelta(days=offset)).isoformat()


@lru_cache(maxsize=1)
def _raw() -> dict[int, dict]:
    return {r["id"]: r for r in yaml.safe_load(_SEED.read_text(encoding="utf-8"))}


def demo_rows():
    return _raw().values()


def demo_row(activity_id: int) -> dict | None:
    return _raw().get(activity_id)


def _meeting(club: dict, campus_names: dict) -> str:
    lines = []
    if club["clubRooms"]:
        rooms = ", ".join(f"{r['location']} ({campus_names[r['campus']]})" for r in club["clubRooms"])
        lines.append(f"동아리방 · {rooms}")
    if club["activitySchedule"]:
        lines.append(f"활동 일정 · {club['activitySchedule']}")
    if club["officialChannels"]:
        channels = ", ".join(f"{c['platform']} {c['reference']}" for c in club["officialChannels"])
        lines.append(f"공식 채널 · {channels}")
    if club["officialWebsite"]:
        lines.append(f"홈페이지 · {club['officialWebsite']}")
    pages = sorted({a["sourcePages"]["detail"] for a in club.get("affiliations", []) if a.get("sourcePages")})
    if pages:
        lines.append(f"출처 · 2026 동아리 홍보책자 {', '.join(f'p.{p}' for p in pages)}")
    if club["recruitmentStatus"] == "unknown":
        lines.append("모집 상태 · 확인 필요")
    return "\n".join(lines)


@lru_cache(maxsize=1)
def _official() -> dict[int, dict]:
    try:
        data = json.loads(_CLUBS.read_text(encoding="utf-8"))
        if data["schemaVersion"] != 1 or set(data["divisionNames"]) != set(get_args(ClubDivision)):
            raise ValueError("unsupported club catalog schema or division codes")
        rows: dict[int, dict] = {}
        for club in data["clubs"]:
            club_id = club["id"]
            affiliations = tuple((a["division"], a["campus"]) for a in club["affiliations"])
            if (
                type(club_id) is not int
                or club_id in rows
                or club_id in _raw()
                or not affiliations
                or any(d not in get_args(ClubDivision) or c not in get_args(Campus) for d, c in affiliations)
            ):
                raise ValueError("invalid club ID or affiliations")
            rows[club_id] = {
                "id": club_id,
                "name": club["name"],
                "category": "club",
                "affiliations": club["affiliations"],
                "tags": club["interestTags"],
                "description": club["description"],
                "meeting": _meeting(club, data["campusNames"]),
                "recruit_start": club["recruitStart"],
                "recruit_end": club["recruitEnd"],
                "recruitment_status": club["recruitmentStatus"],
                "apply_url": None,
            }
            for field in ("recruit_start", "recruit_end"):
                if rows[club_id][field] is not None:
                    date.fromisoformat(rows[club_id][field])
        if not rows:
            raise ValueError("empty club catalog")
        return rows
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ApiError(503, "ACTIVITY_CATALOG_UNAVAILABLE", "동아리 정보를 불러오지 못했어요.", retryable=True) from exc


def _council_meeting(department: dict) -> str:
    lines = [
        f"학생회 · 제{department['councilTerm']}대 총학생회 {department['councilName']}",
        f"캠퍼스 · {_COUNCIL_CAMPUSES[department['campus']]}",
        f"주요 담당 업무 · {' / '.join(department['responsibilities'])}",
    ]
    for channel in department["officialChannels"]:
        if channel["platform"] == "website":
            lines.append(f"홈페이지 · {channel['url']}")
        elif channel["platform"] == "instagram":
            status = " (현 기수 계정 미확인)" if channel["verificationStatus"] == "listed_term_unverified" else ""
            lines.append(f"공식 채널 · 인스타그램 {channel['url']}{status}")
    lines.append(f"출처 · {department['sourceUrl']}")
    return "\n".join(lines)


@lru_cache(maxsize=1)
def _councils() -> dict[int, dict]:
    try:
        data = json.loads(_COUNCILS.read_text(encoding="utf-8"))
        if data["schemaVersion"] != 1:
            raise ValueError("unsupported student council catalog schema")
        reserved_ids = _raw().keys() | _official().keys()
        allowed_tags = set().union(*option_ids().values())
        seen_departments: set[tuple[str, str]] = set()
        rows: dict[int, dict] = {}
        for row in data["departments"]:
            activity_id = row["id"]
            key = (row["campus"], row["name"])
            if (
                type(activity_id) is not int
                or activity_id in rows
                or activity_id in reserved_ids
                or key in seen_departments
                or row["category"] != "student_council"
                or row["campus"] not in _COUNCIL_CAMPUSES
                or not isinstance(row["interestTags"], list)
                or not set(row["interestTags"]) <= allowed_tags
            ):
                raise ValueError("invalid student council ID, campus, department or tags")
            seen_departments.add(key)
            rows[activity_id] = row | {"meeting": _council_meeting(row), "apply_url": None}
        if not rows:
            raise ValueError("empty student council catalog")
        return rows
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ApiError(503, "ACTIVITY_CATALOG_UNAVAILABLE", "학생회 정보를 불러오지 못했어요.", retryable=True) from exc


def raw(activity_id: int) -> dict | None:
    mock = _raw().get(activity_id)
    if mock is not None:
        return mock if mock["category"] not in _REPLACED_DEMO_CATEGORIES else None
    return _official().get(activity_id) or _councils().get(activity_id)


def candidate(row: dict, today: date) -> Candidate:
    if "affiliations" in row:
        affiliations = tuple((item["division"], item["campus"]) for item in row["affiliations"])
        division, campus = affiliations[0]
        return Candidate(
            id=row["id"], name=row["name"], category="club", division=division, campus=campus,
            tags=list(row["tags"]), recruit_start=row["recruit_start"], recruit_end=row["recruit_end"],
            trend=None, needs_check=row["recruitment_status"] == "unknown",
            affiliations=affiliations, recruitment_status=row["recruitment_status"],
        )  # fmt: skip
    if "councilType" in row:
        return Candidate(
            id=row["id"], name=row["name"], category=row["category"], division=None, campus=row["campus"],
            tags=list(row["interestTags"]), recruit_start=None, recruit_end=None, trend=None,
            needs_check=False, recruitment_status="not_applicable",
        )  # fmt: skip
    return Candidate(
        id=row["id"], name=f'[시연용] {row["name"]}', category=row["category"], division=row["division"],
        campus=row["campus"], tags=list(row["tags"]), recruit_start=_day(today, row["start_offset"]),
        recruit_end=_day(today, row["end_offset"]), trend=row["trend"], needs_check=row["needs_check"],
    )  # fmt: skip


def candidates(today: date, category: str = "all") -> list[Candidate]:
    rows = [
        row
        for row in _raw().values()
        if row["category"] not in _REPLACED_DEMO_CATEGORIES and category in ("all", row["category"])
    ]
    if category in ("all", "club"):
        rows.extend(_official().values())
    if category in ("all", "student_council"):
        rows.extend(_councils().values())
    return [candidate(row, today) for row in rows]


def historical_candidate(activity_id: int, today: date) -> Candidate | None:
    row = _raw().get(activity_id) or raw(activity_id)
    return candidate(row, today) if row is not None else None
