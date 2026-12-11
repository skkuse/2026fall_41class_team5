"""Graduation rules + checker (FR-F5-04/08, SDD GraduationChecker). Rules are code/config, never LLM (CON-005).

Rules come from config/graduation/rules.yaml (department x admission year). The synthetic seed catalog keeps
its own demo rule (demo_rules.yaml) so the offline demo still works without a department rule.
"""

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from app.contracts.timetable import GraduationCategory

from . import graduation_table

_DIR = Path(__file__).resolve().parents[3] / "config" / "graduation"


MAJOR_KEYS = ("전공코어", "전공심화", "실험실습", "전공")
SECOND = "복수전공 "  # prefix of the second-major keys ("복수전공 전공코어"); rows with major == "2" count there
TOTAL_KEY = "졸업학점"
_MAJOR_MARK = re.compile(r"\((복수전공|제[2-9]전공|연계전공|융합전공|부전공)\)$")  # set by transcript.gls


def row_major(row: dict) -> str:
    """'1' first major (or not a major row), '2' second major, 'minor' 부전공 — from the GLS 전공 column marker."""
    mark = _MAJOR_MARK.search(row.get("category") or "")
    if str(row.get("major") or "") == "2" or (mark and mark.group(1) != "부전공"):
        return "2"
    return "minor" if mark else "1"


TODO_MARK = "(graduation: todo)"  # the UI groups these notes into "졸업까지 남은 것"


@dataclass(frozen=True)
class Choice:
    label: str
    any_of: tuple[str, ...]
    min: int = 1  # how many of any_of must be completed (e.g. 1만라인프로젝트: 2 of 5)

    def taken(self, completed_codes: set[str]) -> int:
        return len(completed_codes.intersection(self.any_of))


@dataclass(frozen=True)
class AreaSpread:
    key: str
    min_areas: int
    areas: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    category_credits: dict[str, float]
    required_courses: tuple[str, ...] = ()
    recommended: dict[str, tuple[str, ...]] = field(default_factory=dict)
    verified: bool = False
    label: str = "데모 값"
    source_url: str | None = None
    groups: dict[str, tuple[str, ...]] = field(default_factory=dict)  # key -> other names that count toward it
    course_names: dict[str, str] = field(default_factory=dict)
    choices: tuple[Choice, ...] = ()
    area_spread: AreaSpread | None = None
    double_major: dict[str, float] = field(default_factory=dict)
    checks: tuple[str, ...] = ()
    unverified: tuple[str, ...] = ()
    total_credits: float | None = None
    status: tuple[str, ...] = ()  # applied student status ("복수전공 경영학과", "편입생"), shown in the basis note

    def counts(self, key: str, *names: str | None) -> bool:
        return any(n is not None and (n == key or n in self.groups.get(key, ())) for n in names)

    def counts_row(self, key: str, row: dict) -> bool:
        """A completed row counts toward `key`; second-major rows (major == "2") only toward SECOND keys."""
        which = row_major(row)
        category = _MAJOR_MARK.sub("", row.get("category") or "")
        if key.startswith(SECOND):
            return which == "2" and self.counts(key[len(SECOND) :], category, row.get("area"))
        if which != "1" and (key in MAJOR_KEYS or key in self.groups.get("전공", ())):
            return False
        return self.counts(key, category, row.get("area"))


def _flat(items) -> list:
    out: list = []
    for item in items or ():
        out += _flat(item) if isinstance(item, list) else [item]
    return out


def _ordered(credits: dict) -> dict[str, float]:
    """Major keys first, then the rest in file order (YAML merge keys land first otherwise)."""
    major = {k: float(credits[k]) for k in MAJOR_KEYS if k in credits}
    major |= {k: float(v) for k, v in credits.items() if k.startswith(SECOND)}
    return major | {k: float(v) for k, v in credits.items() if k not in major}


def _rule(r: dict) -> Rule:
    required = _flat(r.get("requiredCourses"))
    codes = tuple(c["code"] if isinstance(c, dict) else c for c in required)
    names = {c["code"]: c["name"] for c in required if isinstance(c, dict) and c.get("name")}
    spread = r.get("areaSpread")
    unverified = tuple(_flat(r.get("unverified")))
    return Rule(
        _ordered(r["categoryCredits"]),
        codes,
        {k: tuple(v or ()) for k, v in (r.get("recommendedCourses") or {}).items()},
        bool(r.get("verified", not unverified)),
        r.get("label") or "데모 값",
        r.get("sourceUrl"),
        {k: tuple(v or ()) for k, v in (r.get("groups") or {}).items()},
        names,
        tuple(Choice(c["label"], tuple(c["anyOf"]), int(c.get("min", 1))) for c in r.get("requiredChoices") or ()),
        AreaSpread(spread["key"], int(spread["minAreas"]), tuple(spread["areas"])) if spread else None,
        {k: float(v) for k, v in (r.get("doubleMajor") or {}).items()},
        tuple(_flat(r.get("checks"))),
        unverified,
        float(r["totalCredits"]) if r.get("totalCredits") else None,
    )


def _rules_yaml() -> dict:
    return yaml.safe_load((_DIR / "rules.yaml").read_text(encoding="utf-8")) or {}


def find_rule(department: str | None, admission_year: int | None) -> Rule | None:
    """The hand-checked rule from rules.yaml, else the university-table rule (graduation_table), else None."""
    data = _rules_yaml()
    want = graduation_table.norm(department)
    curated = [r for r in data.get("rules", []) if graduation_table.norm(r["department"]) == want]
    for r in curated:
        lo, hi = r.get("admissionYears", [0, 9999])
        if admission_year is None or lo <= admission_year <= hi:
            return _rule(r)
    if curated:
        return None  # a curated department outside its years: do not fall back to the coarser table
    table = graduation_table.rule_dict(department, admission_year, data.get("_common") or {})
    return _rule(table) if table else None


def curated_departments() -> tuple[str, ...]:
    return tuple(dict.fromkeys(r["department"] for r in _rules_yaml().get("rules", [])))


def departments_with_rules() -> tuple[str, ...]:
    """Curated departments first, then every other department and the 계열제 admission units in the tables."""
    curated = curated_departments()
    seen = {graduation_table.norm(d) for d in curated}
    rest = (*graduation_table.department_names(), *graduation_table.track_names())
    return curated + tuple(d for d in rest if graduation_table.norm(d) not in seen)


GE_KEEP_TRANSFER = "성균인성·리더십"


def _is_ge_key(key: str) -> bool:
    return key not in MAJOR_KEYS and not key.startswith(SECOND) and not key.startswith("DS")


def with_status(
    rule: Rule, admission_year: int | None, *, second_major: str | None = None, transfer: bool = False
) -> Rule:
    """Apply a 복수전공 and/or 편입 status to a department rule (학사제도규정 제32조 ②, 2026 학사제도 안내 p.17~18, 3품 p.147).

    복수전공: the first major switches to its 복수전공 minimums and the second major's 복수전공 minimums are added as
    "복수전공 …" keys (counted from GLS rows marked 복수전공/제2전공). 편입: 성균교양 is recognised from the previous school
    except 성균인성·리더십 2학점, 3품 is exempt and 국제어수업 is 전공 9학점 (2026학년도 이후 편입생)."""
    credits = dict(rule.category_credits)
    groups = dict(rule.groups)
    required, names, choices = rule.required_courses, dict(rule.course_names), rule.choices
    checks, unverified, status = list(rule.checks), list(rule.unverified), list(rule.status)
    spread, double = rule.area_spread, rule.double_major
    if second_major:
        second = find_rule(second_major, admission_year)
        if not rule.double_major:
            unverified.append(
                "1전공 기준표에 복수전공 값이 없어요 (복수전공이 안 되는 학과일 수 있어요). 단일전공 기준으로 계산했어요"
            )
        else:
            credits = {k: v for k, v in credits.items() if k not in MAJOR_KEYS}
            credits = dict(rule.double_major) | credits
        if second is None:
            unverified.append(f"복수전공 학과 '{second_major}'의 규칙을 찾지 못해 복수전공 학점은 계산하지 않았어요")
        elif not second.double_major:
            unverified.append(
                f"{second_major}는 기준표에 복수전공 값이 없어요 (타 학과생 복수전공 불가 학과일 수 있어요)"
            )
        else:
            credits |= {SECOND + k: v for k, v in second.double_major.items()}
            groups[SECOND + "전공"] = tuple(SECOND + k for k in MAJOR_KEYS[:-1])
            checks.append(f"복수전공({second_major})의 필수과목·이수과목군은 그 학과 기준으로 확인해 주세요")
            checks.append("성적표(GLS)에 '복수전공/제2전공'으로 표시된 과목만 복수전공 학점으로 셌어요")
        double = {}
        status.append(f"복수전공 {second_major}")
    if transfer:
        credits = {
            k: v for k, v in credits.items() if not (_is_ge_key(k) or k.startswith("DS")) or k == GE_KEEP_TRANSFER
        }
        credits[GE_KEEP_TRANSFER] = credits.get(GE_KEEP_TRANSFER, 2.0)
        required = tuple(c for c in required if not (c.startswith("GED") or c.startswith("DASF")))
        choices = tuple(
            c for c in choices if not any(code.startswith("GED") or code.startswith("DASF") for code in c.any_of)
        )
        spread = None
        checks = [c for c in checks if "3품" not in c and "국제어수업 18학점" not in c]
        checks.append(
            "편입생: 성균교양은 전적대 학점으로 인정되고 성균인성·리더십 2학점만 따로 들어야 해요. 3품 인증은 면제예요"
        )
        if (admission_year or 0) >= 2024:
            checks.append("편입생 국제어수업: 전공 9학점 이상 (2026학년도 이후 편입생)")
        checks.append("전적대 인정학점은 성적표에 들어온 만큼만 졸업학점에 반영돼요")
        unverified.append("편입생의 DS교육과정 인정 여부는 학과에 확인해 주세요 (계산에서 뺐어요)")
        status.append("편입생")
    return replace(
        rule,
        category_credits=_ordered(credits) if second_major else credits,
        groups=groups,
        required_courses=required,
        course_names=names,
        choices=choices,
        checks=tuple(checks),
        unverified=tuple(unverified),
        area_spread=spread,
        double_major=double,
        status=tuple(status),
    )


def synthetic_rule() -> Rule:
    data = yaml.safe_load((_DIR / "demo_rules.yaml").read_text(encoding="utf-8"))
    return Rule({k: float(v) for k, v in data["synthetic"].items()}, label=data.get("label", "데모 값"))


def completed_totals(rule: Rule, rows: list[dict]) -> dict[str, float]:
    """Credits per rule key; a row counts (once) when its 이수구분 (category) or 영역 (area) is the key or in its group."""
    totals = dict.fromkeys(rule.category_credits, 0.0)
    for row in rows:
        for key in totals:
            if rule.counts_row(key, row):
                totals[key] += row["credits"]
    return totals


def needed_categories(rule: Rule, rows: list[dict]) -> tuple[str, ...]:
    """Unfilled keys plus the names grouped under them, so the solver can match a course's category."""
    done = completed_totals(rule, rows)
    out: list[str] = []
    for key, need in rule.category_credits.items():
        if done[key] < need:
            out += [key, *rule.groups.get(key, ())]
    return tuple(dict.fromkeys(out))


def missing_required(rule: Rule, completed_codes: set[str]) -> tuple[str, ...]:
    return tuple(c for c in rule.required_courses if c not in completed_codes)


def missing_choices(rule: Rule, completed_codes: set[str]) -> tuple[Choice, ...]:
    return tuple(c for c in rule.choices if c.taken(completed_codes) < c.min)


def preferred_codes(rule: Rule, completed_codes: set[str]) -> set[str]:
    """Codes the solver should favour: missing required courses and every untaken option of an unmet choice group."""
    out = set(missing_required(rule, completed_codes))
    for choice in missing_choices(rule, completed_codes):
        out |= set(choice.any_of) - completed_codes
    return out


def areas_taken(rule: Rule, rows: list[dict]) -> set[str]:
    if rule.area_spread is None:
        return set()
    return {area for row in rows for area in rule.area_spread.areas if area in (row.get("area"), row.get("category"))}


def course_label(rule: Rule, code: str) -> str:
    return f"{rule.course_names[code]}({code})" if code in rule.course_names else code


def todo_notes(rule: Rule, rows: list[dict]) -> list[str]:
    """What the credit bars cannot show: missing required courses, 택1 groups, area spread, 복수전공 minimums,
    requirements to check by hand, and values we could not confirm. Each ends with TODO_MARK for the UI."""
    codes = {row["courseCode"] for row in rows}
    notes: list[str] = []
    missing = missing_required(rule, codes)
    if missing:
        notes.append("남은 필수과목: " + ", ".join(course_label(rule, c) for c in missing))
    for choice in missing_choices(rule, codes):
        if choice.min == 1:
            notes.append(f"택1 필수: {choice.label}")
        else:
            notes.append(f"선택 필수: {choice.label} (지금 {choice.taken(codes)}과목)")
    spread = rule.area_spread
    if spread is not None:
        taken = areas_taken(rule, rows)
        if len(taken) < spread.min_areas:
            notes.append(
                f"{spread.key}은 {'·'.join(spread.areas)} 중 {spread.min_areas}개 영역 이상에서 들어야 해요"
                f" (지금 {len(taken)}개 영역)"
            )
    if rule.double_major:
        parts = " · ".join(f"{k} {v:g}" for k, v in rule.double_major.items())
        notes.append(f"복수전공이면 전공 기준이 달라져요: {parts}")
    if rule.checks:
        notes.append("직접 확인: " + " · ".join(rule.checks))
    for item in rule.unverified:
        notes.append(f"확인 못 한 값: {item}")
    return [f"{n} {TODO_MARK}" for n in notes]


class GraduationChecker:
    def __init__(self, rule: Rule | dict[str, float]):
        self.rule = rule if isinstance(rule, Rule) else Rule(dict(rule))
        self.required = self.rule.category_credits

    def check(self, completed: dict[str, float] | list[dict], planned) -> list[GraduationCategory]:
        done = completed_totals(self.rule, completed) if isinstance(completed, list) else completed
        planned_totals = dict.fromkeys(self.required, 0.0)
        for course in planned:
            for key in planned_totals:
                if self.rule.counts(key, course.category):
                    planned_totals[key] += course.credits
        out = [
            GraduationCategory(
                category=category,
                required=need,
                completed=done.get(category, 0),
                planned=planned_totals[category],
            )
            for category, need in self.required.items()
        ]
        if self.rule.total_credits and isinstance(completed, list):
            out.append(
                GraduationCategory(
                    category=TOTAL_KEY,
                    required=self.rule.total_credits,
                    completed=sum(row["credits"] for row in completed),
                    planned=sum(c.credits for c in planned),
                )
            )
        return out
