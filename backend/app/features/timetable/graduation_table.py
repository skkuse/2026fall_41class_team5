"""Graduation rules for every department from the university-wide tables (config/graduation/departments.yaml).

rules.yaml keeps the hand-checked rules (department required courses, 졸업평가 ...). Every other department gets a rule
built here from the 2026 학사제도 안내 tables: major credits per 이수구분, 성균교양 credits for its 모집단위, graduation
credits, and the university-wide checks. Department required courses are not in those tables, so these rules are
marked unverified and say so to the student. Same rule dict shape as rules.yaml (graduation._rule reads both).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

_FILE = Path(__file__).resolve().parents[3] / "config" / "graduation" / "departments.yaml"
SOURCE_URL = "https://ibook.skku.edu/Viewer/2026skku06"
MAJOR_COLUMNS = ("전공코어", "전공심화", "실험실습", "전공")
AREAS = ("인간/문화", "사회/역사", "자연/과학/기술")
NOT_INCLUDED = "학과 필수과목·학과 졸업평가(논문·시험·인턴십 등)는 아직 넣지 않았어요. 학과 홈페이지의 교육과정 로드맵·졸업요건으로 확인해 주세요"
ROADMAP_ONLY = "학과 필수과목은 {year}학년도 교육과정 로드맵의 필수 표시 기준이에요. 학과 졸업평가(논문·시험·인턴십 등)는 학과 홈페이지로 확인해 주세요"
COMMON_ONLY = (
    "{year}학번 학과 전공 이수기준표(전공코어·전공심화 학점)를 찾지 못해 성균교양·DS·3품·졸업학점 같은 대학 공통 "
    "졸업요건만 적용했어요. 전공 학점은 학과 홈페이지로 확인해 주세요"
)
NO_ROADMAP_FOR_YEAR = (
    "학과 필수과목은 {year}학년도 로드맵 기준만 있어요. 내 학번 로드맵과 다를 수 있으니 학과 홈페이지로 확인해 주세요"
)
NO_DS = (
    "DS교육과정(DS기반) 학점은 이 학번·학과의 계열별 표를 찾지 못해 계산에서 뺐어요 (2026 대학요람 p.251은 2025~ 기준)"
)
INTL_EXEMPT = "국제어수업 의무학점 면제 학과예요 (국학 분야·재직자 계약학과). 다른 학과를 복수전공하면 전공 9학점 이상"
DS_2025 = "2025학번 DS기반은 2026 대학요람 표 값이에요 (2025학번 DS 이수표를 따로 찾지 못함)"
MAJOR_PENDING = "전공 학점은 학과에 진입하면 그 학과 기준으로 계산해요. 진입한 학과를 프로필 학과로 바꿔 주세요"
FREE_MAJOR = "자유전공계열은 학과 진입 후 그 학과의 성균교양·전공·수료학점 기준을 따라요 (2026 학사제도 안내 p.20)"


def norm(name: str | None) -> str:
    """'유학·동양학과' == '유학.동양학과' == '유학 동양학과'."""
    return re.sub(r"[\s.·・ㆍ/()\-]", "", name or "")


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    return yaml.safe_load(_FILE.read_text(encoding="utf-8")) or {}


def data() -> dict:
    return _load(_FILE.stat().st_mtime)


def department_names() -> tuple[str, ...]:
    return tuple(data().get("departments", {}))


def track_names() -> tuple[str, ...]:
    return tuple(data().get("tracks", {}))


def _find(section: str, department: str | None) -> tuple[str, dict] | None:
    want = norm(department)
    return next(((n, d) for n, d in data().get(section, {}).items() if norm(n) == want), None)


def _ds(ds_key, effective: int) -> tuple[dict[str, float], list, list[str]]:
    """DS기반 credits + required courses for 이수계열 1~3 (Y26 p.251), only for 2025~ (no older table found)."""
    courses = data().get("ds", {}).get(ds_key) if ds_key else None
    if not courses or effective < 2025:
        return {}, [], [NO_DS]
    notes = [DS_2025] if effective == 2025 else []
    return {"DS기반": 3.0 * len(courses)}, list(courses), notes


def _checks(common: dict, effective: int, *, intl_exempt: bool, group: dict | None, note: str | None) -> list:
    checks: list = [common.get("checks_base", [])]
    if effective >= 2024:
        checks.append(INTL_EXEMPT if intl_exempt else common.get("intl18", []))
    if group and group.get("lab"):
        checks.append("기반교양 중 실험·실습 과목 3학점 필수 (자연과학대학·생명공학대학 계열)")
    if group and group.get("abeek"):
        checks.append("공학교육인증(ABEEK) 학과면 자연과학기반에서 필수과목 포함 18학점 이상 + 공학인증 전공 필수과목")
    if note:
        checks.append(note)
    return checks


def _base(common: dict, effective: int) -> tuple[list, list]:
    required = [common["english"]] if common.get("english") else []
    choices = [common["writing"]] if effective >= 2025 and common.get("writing") else []
    return required, choices


def track_rule(name: str, track: dict, year: int | None, common: dict) -> dict | None:
    """계열제 입학생 (학과 진입 전): 성균교양·DS·수료학점은 계열 기준, 전공 학점은 진입 학과가 정해지면 그 학과 기준."""
    first = int(track.get("from", 2021))
    effective = year if year is not None else 2026
    if effective < first:
        return None
    credits: dict[str, float] = {}
    spread = None
    unverified: list[str] = []
    if track.get("ge"):
        group = data()["ge"][track["ge"]]
        credits, spread, ge_note = _ge(group, effective)
        unverified += [ge_note] if ge_note else []
    else:
        group = None
        unverified.append(FREE_MAJOR)
    ds_credits, ds_courses, ds_notes = _ds(track.get("ds"), effective)
    credits |= ds_credits
    required, choices = _base(common, effective)
    entry = " · ".join(track["departments"])
    rule: dict = {
        "department": name,
        "label": f"2026 학사제도 안내 {name} 기준 (학과 진입 전)",
        "sourceUrl": SOURCE_URL,
        "categoryCredits": credits,
        "groups": common.get("groups", {}),
        "requiredCourses": required + ds_courses,
        "requiredChoices": choices,
        "checks": [
            f"학과 진입 전이에요. 진입할 수 있는 학과: {entry}",
            *_checks(common, effective, intl_exempt=False, group=group, note=None),
        ],
        "unverified": [MAJOR_PENDING, *unverified, *(n for n in ds_notes if n != NO_DS or track.get("ds"))],
        "verified": False,
    }
    if track.get("total"):
        rule["totalCredits"] = float(track["total"])
    if spread:
        rule["areaSpread"] = spread
    return rule


def _band(table: dict, year: int | None):
    """(first year of the row, value) for the admission year; year None = the newest row."""
    keys = sorted(int(k) for k in table)
    if year is None:
        start = keys[-1]
    else:
        fit = [k for k in keys if k <= year]
        if not fit:
            return None, None
        start = fit[-1]
    return start, table.get(start, table.get(str(start)))


def _cell(text: str) -> tuple[float | None, float | None, bool]:
    """'39/30' -> (39, 30, True); '42/**' -> (42, None, True); '39' -> (39, None, False); '-' -> (None, None, True)."""
    if "/" not in text:
        return (None if text in ("-", "**") else float(text)), None, text in ("-", "**")
    single, double = text.split("/")

    def num(v: str) -> float | None:
        return float(v) if v not in ("**", "-") and float(v) > 0 else None

    return num(single), num(double), True


def _band_label(dept: dict, start: int) -> str:
    keys = sorted(int(k) for k in dept["major"])
    later = [k for k in keys if k > start]
    end = later[0] - 1 if later else 2026
    return f"{start}학번" if start == end else f"{start}~{end}학번"


def _ge(group: dict, year: int) -> tuple[dict[str, float], dict | None, str | None]:
    """성균교양 credits (H06 p.20~22) for the 모집단위 group, the area-spread rule, and a note when no table fits."""
    tier = 2025 if year >= 2025 else 2024 if year == 2024 else 2021
    _start, base = _band(group["base"], tier)
    if base is None:
        return {}, None, "성균교양 학점은 이 학번 표를 찾지 못해 계산에서 뺐어요"
    credits: dict[str, float] = {"성균인성·리더십": 2, "고전·명저": 3, "창의": 3, "소통과사고": 4}
    spread = None
    if tier == 2025:
        credits["글로벌"] = 4
        credits |= {area: float(v) for area, v in zip(AREAS, group["balanced"], strict=True) if v}
    else:
        credits["글로벌"] = 4 if tier == 2024 else 6
        credits["균형교양"] = 6
        spread = {"key": "균형교양", "minAreas": 2, "areas": list(AREAS)}
    credits["기반교양"] = float(base)
    return credits, spread, None


def _dept_required(dept: dict, effective: int) -> tuple[list, list, str]:
    """Department required courses / choice groups read from the 교육과정 로드맵 (keys = roadmap year)."""
    table = dept.get("roadmap") or {}
    if not table:
        return [], [], NOT_INCLUDED
    exact = table.get(effective, table.get(str(effective)))
    if exact is not None:
        year, row = effective, exact
    else:
        year = max(int(k) for k in table)
        row = table.get(year, table.get(str(year)))
    choices = [{"label": c["label"], "anyOf": c["anyOf"], "min": c.get("min", 1)} for c in row.get("choices") or []]
    extra = f". {row['note']}" if row.get("note") else ""
    if exact is None:  # another year's roadmap: show it as a hint, never as a hard requirement
        names = [c["name"] for c in row.get("required") or []] + [c["label"] for c in choices]
        hint = f" ({year} 로드맵 필수: {', '.join(names)})" if names else ""
        return [], [], NO_ROADMAP_FOR_YEAR.format(year=year) + hint + extra
    return list(row.get("required") or []), choices, ROADMAP_ONLY.format(year=year) + extra


def common_only_rule(name: str, dept: dict, year: int | None, common: dict) -> dict:
    """No 전공 이수기준표 row for this admission year: only the university-wide rules (성균교양·DS·3품·총학점)."""
    effective = year if year is not None else 2026
    group = data()["ge"][dept["ge"]]
    credits, spread, ge_note = _ge(group, effective)
    ds_credits, ds_courses, ds_notes = _ds(dept.get("ds"), effective)
    credits |= ds_credits
    required, choices = _base(common, effective)
    rows = [(int(k), v) for k, v in dept["major"].items() if v]
    nearest = min(rows, key=lambda kv: abs(kv[0] - effective)) if rows else None
    rule: dict = {
        "department": name,
        "label": f"2026 학사제도 안내 대학 공통 졸업요건 ({effective}학번, 학과 전공 기준표 없음)",
        "sourceUrl": SOURCE_URL,
        "categoryCredits": credits,
        "groups": common.get("groups", {}),
        "requiredCourses": required + ds_courses,
        "requiredChoices": choices,
        "checks": _checks(
            common, effective, intl_exempt=bool(dept.get("intl_exempt")), group=group, note=dept.get("note")
        ),
        "unverified": [COMMON_ONLY.format(year=effective), *ds_notes, *([ge_note] if ge_note else [])]
        + (["2020학번 이전 성균교양 기준은 2021학번 표로 대신했어요"] if effective < 2021 else []),
        "verified": False,
    }
    if nearest:
        rule["totalCredits"] = float(nearest[1].split()[4])
        rule["unverified"].append(
            f"졸업학점은 가장 가까운 {nearest[0]}학번 기준({nearest[1].split()[4]}학점)으로 잡았어요"
        )
    if spread:
        rule["areaSpread"] = spread
    return rule


def rule_dict(department: str | None, year: int | None, common: dict) -> dict | None:
    """A rules.yaml-shaped rule for the department and admission year, or None when the tables have no row."""
    track = _find("tracks", department)
    if track is not None:
        return track_rule(track[0], track[1], year, common)
    found = _find("departments", department)
    if found is None:
        return None
    name, dept = found
    start, row = _band(dept["major"], year)
    if row is None:
        return common_only_rule(name, dept, year, common)
    core, deep, lab, total, grad = row.split()
    credits: dict[str, float] = {}
    double: dict[str, float] = {}
    double_ok = True
    for key, text in zip(MAJOR_COLUMNS, (core, deep, lab, total), strict=True):
        single, dm, ok = _cell(text)
        double_ok = double_ok and ok
        if single is not None:
            credits[key] = single
        if dm is not None:
            double[key] = dm
    group = data()["ge"][dept["ge"]]
    effective = year if year is not None else start
    ge, spread, ge_note = _ge(group, effective)
    credits |= ge
    ds_credits, ds_courses, ds_notes = _ds(dept.get("ds"), effective)
    credits |= ds_credits
    checks = _checks(common, effective, intl_exempt=bool(dept.get("intl_exempt")), group=group, note=dept.get("note"))
    required, choices = _base(common, effective)
    dept_required, dept_choices, req_note = _dept_required(dept, effective)
    unverified = [req_note, *ds_notes] + ([ge_note] if ge_note else [])
    rule: dict = {
        "department": name,
        "label": f"2026 학사제도 안내 학과별 이수기준표 ({_band_label(dept, start)}, 단일전공 기준)",
        "sourceUrl": SOURCE_URL,
        "totalCredits": float(grad),
        "categoryCredits": credits,
        "groups": common.get("groups", {}),
        "requiredCourses": required + ds_courses + dept_required,
        "requiredChoices": choices + dept_choices,
        "checks": checks,
        "unverified": unverified,
        "verified": False,
    }
    if spread:
        rule["areaSpread"] = spread
    if double and double_ok:
        rule["doubleMajor"] = double
    return rule
