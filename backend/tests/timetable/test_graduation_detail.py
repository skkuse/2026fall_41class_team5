"""Detailed graduation rules (FR-F5-04/08): admission-year groups, 택1 groups, 균형교양 area spread, 복수전공 minimums,
by-hand checks and unconfirmed values. Values are checked against the public sources cited in rules.yaml."""

import pytest

from app.features.timetable.graduation import (
    TODO_MARK,
    TOTAL_KEY,
    GraduationChecker,
    areas_taken,
    find_rule,
    missing_choices,
    preferred_codes,
    todo_notes,
)
from app.features.timetable.models import Course


def row(code, credits=3, category="교양", area=""):
    return {"courseCode": code, "courseName": code, "credits": credits, "category": category, "area": area}


@pytest.mark.parametrize(
    ("department", "year", "expected"),
    [
        # 2026 요람 p.233 / 2025 학점이수표 p.229-230 / 2026 학사제도 안내 p.38 (2024~2026), p.40 (2021~2023)
        ("소프트웨어학과", 2026, {"전공코어": 21, "전공심화": 33, "실험실습": 2, "전공": 56}),
        ("소프트웨어학과", 2024, {"전공코어": 21, "전공심화": 33, "실험실습": 2, "전공": 56}),
        ("소프트웨어학과", 2021, {"전공코어": 33, "전공심화": 21, "실험실습": 2, "전공": 56}),
        ("전자전기공학부", 2025, {"전공코어": 33, "전공심화": 18, "실험실습": 6, "전공": 57}),
        ("전자전기공학부", 2023, {"전공코어": 34, "전공심화": 21, "실험실습": 8, "전공": 63}),  # + eee.skku.edu
        ("경영학과", 2026, {"전공코어": 33, "전공심화": 18, "전공": 51}),
        ("경영학과", 2022, {"전공코어": 33, "전공심화": 27, "전공": 60}),  # + biz.skku.edu 공지
    ],
)
def test_major_minimums_match_the_catalog(department, year, expected):
    rule = find_rule(department, year)
    assert {k: rule.category_credits[k] for k in expected} == expected
    assert list(rule.category_credits)[: len(expected)] == list(expected)  # major keys first


def test_liberal_arts_change_by_admission_year():
    # 2026 학사제도 안내 p.20-22: 글로벌 6 -> 4 from 2024, 균형 6 (any 2 areas) -> 지정 영역 from 2025
    old, mid, new = (find_rule("소프트웨어학과", y) for y in (2022, 2024, 2026))
    assert old.category_credits["글로벌"] == 6 and mid.category_credits["글로벌"] == 4
    assert old.category_credits["균형교양"] == 6 and old.area_spread.min_areas == 2
    assert "균형교양" not in new.category_credits and new.area_spread is None
    assert (new.category_credits["인간/문화"], new.category_credits["사회/역사"]) == (3, 3)
    biz = find_rule("경영학과", 2026)  # 사회과학계열 row: 인간/문화 3 + 자연/과학/기술 3, 기반 9
    assert biz.category_credits["자연/과학/기술"] == 3 and biz.category_credits["기반교양"] == 9
    assert (
        sum(
            v
            for k, v in new.category_credits.items()
            if k not in ("전공코어", "전공심화", "실험실습", "전공", "DS기반")
        )
        == 40
    )


def test_double_major_minimums_by_year():
    assert find_rule("소프트웨어학과", 2022).double_major == {"전공코어": 33, "전공심화": 3, "실험실습": 2, "전공": 38}
    assert find_rule("전자전기공학부", 2021).double_major == {"전공코어": 28, "전공심화": 14, "실험실습": 4, "전공": 46}
    assert find_rule("경영학과", 2023).double_major == {"전공코어": 33, "전공심화": 9, "전공": 42}


def test_required_courses_follow_the_roadmap_year():
    basic = {"SWE2015", "SWE2001", "SWE2016", "SWE3005"}  # 졸업평가 지침 제9절: 2024학번부터
    assert basic <= set(find_rule("소프트웨어학과", 2025).required_courses)
    assert basic <= set(find_rule("소프트웨어학과", 2024).required_courses)
    assert not basic & set(find_rule("소프트웨어학과", 2023).required_courses)
    ee21 = find_rule("전자전기공학부", 2021)  # 2021학년도 로드맵: 공학인증 필수 = 2022~2024와 같음
    assert ee21.required_courses == find_rule("전자전기공학부", 2023).required_courses
    assert {"EEE2009", "ICE3037", "GEDB001", "ICE2016"} <= set(ee21.required_courses)
    ee24, ee26 = find_rule("전자전기공학부", 2024), find_rule("전자전기공학부", 2026)
    assert {"GEDB001", "GEDB002"} <= set(ee24.required_courses)  # both 미적분학 before 2025
    assert "GEDB001" not in ee26.required_courses
    assert any("미분적분학" in c.label for c in ee26.choices)


def test_business_core_courses_are_all_required_from_2021():
    core = {"BIZ2021", "BIZ2022", "BUS2003", "BUS2005", "BUS2006", "BUS2007", "BUS2013", "BUS2015", "BUS2028",
            "BUS3008", "BUS3045"}  # fmt: skip
    for year in (2021, 2024, 2026):
        assert core <= set(find_rule("경영학과", year).required_courses)
    assert "관리회계(BIZ2021)" in todo_notes(find_rule("경영학과", 2022), [])[0]


def test_choice_groups_are_met_by_any_option():
    rule = find_rule("소프트웨어학과", 2026)
    assert [c.label for c in missing_choices(rule, set())] == [c.label for c in rule.choices]
    assert rule.choices[0].label not in [c.label for c in missing_choices(rule, {"GEDW002"})]
    assert {"GEDW001", "GEDW002", "GEDW004", "SWE2015"} <= preferred_codes(rule, set())
    assert "GEDW001" not in preferred_codes(rule, {"GEDW004"})


def test_ten_thousand_line_needs_two_of_five():
    rule = find_rule("소프트웨어학과", 2022)  # 졸업평가 지침 제8절
    ten_k = next(c for c in rule.choices if c.min == 2)
    assert ten_k in missing_choices(rule, {"SWE3004"})
    assert ten_k not in missing_choices(rule, {"SWE3004", "SWE3022"})
    assert "SWE3004" not in preferred_codes(rule, {"SWE3004"}) and "SWE3022" in preferred_codes(rule, {"SWE3004"})
    notes = todo_notes(rule, [row("SWE3004", category="전공코어")])
    assert any(n.startswith("선택 필수: 1만라인프로젝트") and "(지금 1과목)" in n for n in notes)
    assert any("산학협력프로젝트" in c.label for c in missing_choices(rule, set()))
    assert not any(c.min == 2 or "산학협력" in c.label for c in find_rule("소프트웨어학과", 2021).choices)


def test_department_graduation_evaluation_by_year():
    checks = {y: " ".join(find_rule("소프트웨어학과", y).checks) for y in (2021, 2023, 2026)}
    assert "연구논문" in checks[2021] and "인턴십" in checks[2021]
    assert "연구논문" not in checks[2023] and "B학점(3.0) 이상" in checks[2023]
    assert "B학점" not in checks[2026] and "캡스톤설계프로젝트(SWE3028)" in checks[2026]
    assert "국제어수업 18학점" in checks[2026] and "국제어수업" not in checks[2023]  # 2024학번부터
    assert "ICE3037" in " ".join(find_rule("전자전기공학부", 2022).checks)
    assert "TOEIC 820" in " ".join(find_rule("경영학과", 2021).checks)


def test_area_spread_counts_distinct_areas():
    rule = find_rule("경영학과", 2023)
    rows = [row("GEDH001", area="인간/문화"), row("GEDH002", area="인간/문화")]
    assert areas_taken(rule, rows) == {"인간/문화"}
    assert any("2개 영역 이상" in n and "지금 1개" in n for n in todo_notes(rule, rows))
    rows.append(row("GEDS001", area="사회/역사"))
    assert not any("2개 영역 이상" in n for n in todo_notes(rule, rows))


def test_todo_notes_name_courses_and_say_what_is_unconfirmed():
    notes = todo_notes(find_rule("소프트웨어학과", 2024), [row("GEDG001", 2, area="글로벌")])
    assert all(n.endswith(TODO_MARK) for n in notes)
    text = "\n".join(notes)
    assert "영어쓰기" not in text and "남은 필수과목: 자료구조개론(SWE2015)" in text  # 2024: 기초필수
    assert "복수전공이면 전공 기준이 달라져요: 전공코어 21 · 전공심화 15 · 실험실습 2 · 전공 38" in text
    assert "직접 확인: 졸업 평점평균 2.50 이상" in text
    assert "확인 못 한 값: 1만라인프로젝트 B학점 이상 조건" in text
    assert "전공 학점은" not in text  # every major minimum now has a per-year source
    first = todo_notes(find_rule("소프트웨어학과", 2026), [])
    assert any(n.startswith("남은 필수과목: 영어쓰기(GEDG001)") and "자료구조개론(SWE2015)" in n for n in first)
    assert not any(n.startswith("확인 못 한 값") for n in first)  # 2026: every value confirmed
    assert find_rule("소프트웨어학과", 2026).verified and not find_rule("소프트웨어학과", 2024).verified


def test_checker_adds_a_total_credit_bar():
    rule = find_rule("소프트웨어학과", 2026)
    planned = [Course("X", "SWE3002", "소프트웨어공학개론", 3, "전공코어", (("MON", 1, 1),))]
    status = {s.category: s for s in GraduationChecker(rule).check([row("GEDG001", 2)], planned)}
    total = status[TOTAL_KEY]
    assert (total.required, total.completed, total.planned) == (130, 2, 3)
