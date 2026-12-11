"""Stage-2 rules (FR-F5-04/07/08): department rules, 409/422, required-course preference, area counting,
condition relaxation and the commuter day preference. Synthetic data only."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.features.timetable import relax
from app.features.timetable.graduation import GraduationChecker, Rule, completed_totals, find_rule
from app.features.timetable.models import Course, SolverRequest
from app.features.timetable.solver import solve
from app.main import create_app

THIS_YEAR = date.today().year  # freshman = admitted this year (computed, never stored)
REQ = {"semester": "2027-1", "request": "", "residence": "commute", "conditions": {"minCredits": 3, "maxCredits": 9}}


@pytest.fixture()
def real(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "g.sqlite"))
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


def set_profile(user, department, year):
    c = db.conn()
    with db.LOCK:
        c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user,))
        c.execute("UPDATE users SET department=?, admission_year=? WHERE user_id=?", (department, year, user))
        c.commit()


def gen(client, user, body=REQ):
    return client.post("/api/v1/timetables/generate", headers={"X-Dev-User": user}, json=body)


def test_enrolled_student_without_transcript_is_warned_not_blocked(real, no_catalog):
    gen(real, "warm")  # creates the schema
    set_profile("old", "소프트웨어학과", 2021)
    res = gen(real, "old")
    assert res.status_code == 200 and res.json()["status"] == "ok"
    assert any("transcript: missing" in n for n in res.json()["parsedConditions"]["notes"])
    set_profile("new", "소프트웨어학과", THIS_YEAR)  # freshman: no warning
    notes = gen(real, "new").json()["parsedConditions"]["notes"]
    assert not any("transcript: missing" in n for n in notes)


def test_department_without_rule_gets_422_on_real_catalog(real, tiny_catalog):
    gen(real, "warm")
    set_profile("ce", "컴퓨터공학과", THIS_YEAR)  # offered by onboarding, but no such department in the 2026 요람
    res = gen(real, "ce")
    assert res.status_code == 422 and res.json()["error"]["code"] == "GRADUATION_RULE_NOT_FOUND"
    assert "소프트웨어학과" in res.json()["error"]["message"]
    set_profile("sw", "소프트웨어학과", THIS_YEAR)
    res = gen(real, "sw")
    body = res.json()
    assert res.status_code == 200, body
    assert body["status"] == "ok"
    assert "졸업요건 기준: 2026 대학요람·학과 졸업평가 지침 (단일전공 기준)" in body["parsedConditions"]["notes"]
    status = {g["category"]: g for g in body["plans"][0]["graduationStatus"]}
    assert (status["전공코어"]["required"], status["전공심화"]["required"], status["전공"]["required"]) == (21, 33, 56)
    assert status["인간/문화"]["required"] == 3 and status["사회/역사"]["required"] == 3  # 2025~ 지정 영역
    assert status["DS기반"]["required"] == 9 and status["졸업학점"]["required"] == 130
    todos = [n for n in body["parsedConditions"]["notes"] if n.endswith("(graduation: todo)")]
    assert any(n.startswith("남은 필수과목: 영어쓰기(GEDG001)") for n in todos)
    assert any(n.startswith("직접 확인:") for n in todos)


def test_rule_lookup_by_department_and_year():
    rule = find_rule("소프트웨어학과", 2026)
    assert rule is not None and rule.verified and rule.source_url
    assert rule.category_credits["전공코어"] == 21 and "GEDG001" in rule.required_courses
    assert find_rule("소프트웨어학과", 2020) is None  # before the DS curriculum: not collected
    assert find_rule("없는학과", 2026) is None


def test_completed_rows_count_by_category_or_area():
    rule = Rule({"전공코어": 6, "교양": 6, "DS": 3})
    rows = [
        {"category": "전공", "area": "전공코어", "credits": 3},
        {"category": "교양", "area": "의사소통", "credits": 2},
        {"category": "DS", "area": "DS기반(공통)", "credits": 2},
    ]
    assert completed_totals(rule, rows) == {"전공코어": 3, "교양": 2, "DS": 2}
    grouped = Rule({"전공": 6, "균형교양": 6}, groups={"전공": ("전공코어",), "균형교양": ("사회/역사", "인간/문화")})
    rows2 = [*rows, {"category": "교양", "area": "사회/역사", "credits": 3}]
    assert completed_totals(grouped, rows2) == {"전공": 3, "균형교양": 3}  # a 전공/전공코어 row counts once
    status = GraduationChecker(rule).check(rows, planned=[])
    assert [(s.category, s.completed, s.required) for s in status] == [("전공코어", 3, 6), ("교양", 2, 6), ("DS", 2, 3)]


A = Course("A", "AAA1001", "가", 3, "교양", (("MON", 1, 1),))
B = Course("B", "BBB1001", "나", 3, "교양", (("TUE", 1, 1),))
C = Course("C", "REQ1001", "필수", 3, "교양", (("WED", 1, 1),))
FRI = Course("F", "FRI1001", "금", 3, "교양", (("FRI", 1, 1),))


def test_missing_required_course_is_preferred():
    plans = solve([A, B, C], SolverRequest(min_credits=3, max_credits=3, preferred_codes=frozenset({"REQ1001"})))
    assert plans[0].courses[0].code == "REQ1001"


def test_commuters_prefer_fewer_campus_days():
    same_day = Course("D", "DDD1001", "다", 3, "교양", (("MON", 2, 2),))
    pool = [A, B, same_day]
    commuter = solve(pool, SolverRequest(min_credits=6, max_credits=6, commute=True))
    assert {c.code for c in commuter[0].courses} == {"AAA1001", "DDD1001"}  # both on Monday


def test_relax_names_the_blocking_condition_with_a_concrete_suggestion():
    req = SolverRequest(min_credits=9, max_credits=9, free_days=("FRI",))
    conflicts, suggestions = relax.explain([A, B, FRI], req)
    assert any(c[1] == "금요일 공강을 지키면 9학점을 채울 수 없어요." for c in conflicts)
    assert {"minCredits": 6} in [s.change for s in suggestions]
    assert {"freeDays": []} in [s.change for s in suggestions]


def test_infeasible_response_carries_relax_suggestions(real, no_catalog):
    every = [{"day": d, "startPeriod": 1, "endPeriod": 6} for d in ("MON", "TUE", "WED", "THU", "FRI")]
    body = gen(real, "x", {**REQ, "conditions": {"minCredits": 3, "maxCredits": 9, "avoidSlots": every}}).json()
    assert body["status"] == "infeasible"
    assert {"avoidSlots": []} in [s["change"] for s in body["failure"]["suggestions"]]
    assert body["failure"]["conflicts"][0]["conditions"] == ["avoidSlots"]


def test_catalog_ge_and_ds_codes_map_to_gls_areas():
    from app.features.timetable.catalog_source import _ge_area

    assert _ge_area("GEDG001") == "글로벌" and _ge_area("GEDW002") == "소통과사고"
    assert _ge_area("GEDB028") == "자연과학기반" and _ge_area("GEDN005") == "자연/과학/기술"
    assert _ge_area("DASF003") == "DS기반" and _ge_area("DASA001") == "DS심화"
    assert _ge_area("GETS001") == "교양"


def test_every_department_in_the_university_tables_has_a_rule():
    """departments.yaml (H06 p.20~22, p.38~41): each department x its admission years builds a sane rule."""
    from app.features.timetable import graduation_table
    from app.features.timetable.graduation import departments_with_rules

    names = graduation_table.department_names()
    assert len(names) >= 60 and set(departments_with_rules()) >= set(names)
    for name in names:
        for year in range(2021, 2027):
            rule = find_rule(name, year)
            major = rule.category_credits
            if "전공" not in major:  # no 전공 table row for this year: university-wide rules only
                assert any("대학 공통" in u for u in rule.unverified), (name, year)
                continue
            assert major["전공"] >= max(major.get(k, 0) for k in ("전공코어", "전공심화", "실험실습")), (name, year)
            assert rule.total_credits and rule.total_credits >= major["전공"], (name, year)
            assert not rule.verified and any("학과 필수과목" in u for u in rule.unverified)


def test_university_table_values_by_department_and_year():
    kor = find_rule("국어국문학과", 2026)
    assert (kor.category_credits["전공코어"], kor.category_credits["전공"], kor.total_credits) == (42, 63, 120)
    assert kor.double_major == {"전공": 42}  # "**": only the major total for 복수전공
    assert "사회/역사" in kor.category_credits and "인간/문화" not in kor.category_credits  # 인문계열 0/3/3
    assert any("면제" in c for c in kor.checks)  # 국학 분야: 국제어수업 면제
    old = find_rule("유학·동양학과", 2022)  # '·' spelled differently from the table's '.'
    assert old.category_credits["전공코어"] == 42 and old.category_credits["글로벌"] == 6
    assert old.area_spread is not None and old.area_spread.min_areas == 2
    mech = find_rule("기계공학부", 2023)
    assert (mech.category_credits["실험실습"], mech.double_major["실험실습"]) == (13, 9)
    assert find_rule("기계공학부", 2024).category_credits["기반교양"] == 18
    assert find_rule("나노공학과", 2026).category_credits["전공코어"] == 43
    assert find_rule("나노공학과", 2025).category_credits["전공코어"] == 45
    semi = find_rule("반도체시스템공학과", 2024)
    assert semi.double_major == {} and semi.category_credits["기반교양"] == 12  # no 복수전공 at all
    assert "전공" not in find_rule("양자정보공학과", 2024).category_credits  # first admitted 2025: common rules only
    assert "전공" not in find_rule("국어국문학과", 2020).category_credits
    assert find_rule("소프트웨어학과", 2020) is None  # curated department: no fallback to the coarse table
    assert find_rule("소프트웨어학과", 2026).label.startswith("2026 대학요람·학과 졸업평가 지침")


def test_department_from_university_table_gets_a_timetable(real, tiny_catalog):
    gen(real, "warm")
    set_profile("kor", "국어국문학과", 2025)
    body = gen(real, "kor").json()
    assert body["status"] == "ok", body
    notes = body["parsedConditions"]["notes"]
    assert any(n.startswith("졸업요건 기준: 2026 학사제도 안내 학과별 이수기준표") and "unverified" in n for n in notes)
    assert any("학과 필수과목" in n for n in notes)
    status = {g["category"]: g for g in body["plans"][0]["graduationStatus"]}
    assert status["전공"]["required"] == 63 and status["졸업학점"]["required"] == 120


def test_department_required_courses_from_2026_roadmap():
    mech = find_rule("기계공학부", 2026)
    assert {"EME2012", "EME2008", "EME2007", "EME2009", "EME3091"} <= set(mech.required_courses)
    assert any({"EME3058", "EME3068"} <= set(c.any_of) for c in mech.choices)  # 종합설계실습 or 스마트카융합종합설계
    assert any("ABEEK" in u for u in mech.unverified)
    old = find_rule("기계공학부", 2025)  # another year's roadmap: a hint, never a hard requirement
    assert "EME2012" not in old.required_courses and any("고체역학" in u for u in old.unverified)
    assert "SWF2001" in find_rule("사회복지학과", 2026).required_courses
    civil = find_rule("건설환경공학부", 2026)  # only what both programs require is hard
    assert "CAL2001" in civil.required_courses and any("토질역학" in u for u in civil.unverified)
    kor = find_rule("국어국문학과", 2026)
    assert any("필수 표시가 없어요" in u for u in kor.unverified)
    ai = find_rule("글로벌융합학부 인공지능융합전공", 2026)
    assert "EQI2006" not in ai.required_courses and any("트랙" in u for u in ai.unverified)


def test_every_department_has_a_roadmap_answer():
    from app.features.timetable import graduation_table

    depts = graduation_table.data()["departments"]
    assert all("roadmap" in d for d in depts.values())
    ds = find_rule("글로벌융합학부 데이터사이언스융합전공", 2025)
    assert ds.category_credits["전공코어"] == 39 and any("인공지능융합전공으로 통합" in u for u in ds.unverified)
    bio = find_rule("바이오신약·규제과학과", 2026)
    assert bio.category_credits["전공코어"] == 44 and any("신설" in u for u in bio.unverified)


def test_year_without_a_major_table_gets_common_rules_only():
    rule = find_rule("글로벌융합학부 데이터사이언스융합전공", 2026)  # merged away in 2026: no 2026 row
    assert not any(k in rule.category_credits for k in ("전공", "전공코어", "전공심화"))
    assert rule.category_credits["글로벌"] == 4 and rule.total_credits == 120
    assert any("대학 공통" in u for u in rule.unverified)
    old = find_rule("기계공학부", 2019)  # before the 2021 tables
    assert old.total_credits == 130 and "전공" not in old.category_credits
    assert any("2020학번 이전" in u for u in old.unverified)
