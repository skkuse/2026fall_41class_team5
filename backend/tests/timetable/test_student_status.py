"""계열제 입학생, 복수전공, 편입생 graduation rules (학사제도규정 제10조·제32조, 2026 학사제도 안내 p.17~22, p.147).
Synthetic rows only."""

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.features.memory import db
from app.features.timetable import academic_status, catalog_source, store
from app.features.timetable import service as svc
from app.features.timetable.graduation import (
    SECOND,
    GraduationChecker,
    completed_totals,
    departments_with_rules,
    find_rule,
    todo_notes,
    with_status,
)
from app.features.timetable.models import Course
from app.features.transcript import gls
from app.features.transcript import store as completed_store
from app.main import create_app

REQ = {"semester": "2027-1", "residence": "commute", "conditions": {"minCredits": 3, "maxCredits": 9}}


@pytest.fixture()
def real(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "s.sqlite"))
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


def gen(client, user, request=""):
    return client.post("/api/v1/timetables/generate", headers={"X-Dev-User": user}, json={**REQ, "request": request})


# ---------------------------------------------------------------- 계열제 (대계열) 입학생


def test_tracks_have_ge_ds_and_total_but_no_major_yet():
    eng = find_rule("공학계열", 2026)
    assert eng.category_credits["기반교양"] == 18 and eng.category_credits["DS기반"] == 6
    assert not any(k in eng.category_credits for k in ("전공", "전공코어"))
    assert eng.total_credits == 130 and {"DASF003", "DASF008"} <= set(eng.required_courses)
    assert any("기계공학부" in c for c in eng.checks) and any("학과에 진입하면" in u for u in eng.unverified)
    hum = find_rule("인문과학계열", 2023)
    assert hum.total_credits == 120 and hum.category_credits["글로벌"] == 6 and hum.area_spread is not None
    assert "DS기반" not in hum.category_credits  # no 2021~2024 DS table
    sci = find_rule("자연과학계열", 2021)
    assert sci.category_credits["기반교양"] == 24  # 2021~2023: 자연과학계열 기반 24
    assert find_rule("사회과학계열", 2026).category_credits["인간/문화"] == 3  # 사회계열 3/0/3
    free = find_rule("자유전공계열", 2025)
    assert free.total_credits is None and any("자유전공계열" in u for u in free.unverified)
    assert find_rule("자유전공계열", 2024) is None  # first admitted 2025
    assert {"인문과학계열", "사회과학계열", "자연과학계열", "공학계열", "자유전공계열"} <= set(departments_with_rules())


def test_department_ds_by_track_from_2025():
    assert find_rule("기계공학부", 2026).category_credits["DS기반"] == 6  # 이수계열2
    assert find_rule("지능형소프트웨어학과", 2026).category_credits["DS기반"] == 9  # 이수계열3
    assert "DASF007" in find_rule("국어국문학과", 2026).required_courses  # 이수계열1
    assert "DS기반" not in find_rule("기계공학부", 2024).category_credits
    assert "DS기반" not in find_rule("양자정보공학과", 2026).category_credits  # 이수계열 not listed


# ---------------------------------------------------------------- 복수전공


def test_double_major_switches_first_major_and_adds_second():
    base = find_rule("소프트웨어학과", 2025)
    rule = with_status(base, 2025, second_major="경영학과")
    c = rule.category_credits
    assert (c["전공코어"], c["전공심화"], c["전공"]) == (21, 15, 38)  # SW 복수전공 기준
    assert (c[SECOND + "전공코어"], c[SECOND + "전공심화"], c[SECOND + "전공"]) == (33, 9, 42)  # 경영 복수전공 기준
    assert list(c)[:4] == ["전공코어", "전공심화", "실험실습", "전공"]
    assert rule.status == ("복수전공 경영학과",) and rule.double_major == {}
    assert not any("복수전공이면" in n for n in todo_notes(rule, []))


def test_second_major_rows_count_only_toward_second_major():
    rule = with_status(find_rule("소프트웨어학과", 2025), 2025, second_major="경영학과")
    rows = [
        {"courseCode": "SWE2001", "credits": 3, "category": "전공", "area": "전공코어"},
        {"courseCode": "BUS2003", "credits": 3, "category": "전공(복수전공)", "area": "전공코어"},
        {"courseCode": "BUS2006", "credits": 3, "category": "전공(제2전공)", "area": "전공코어"},
        {"courseCode": "ECO2001", "credits": 3, "category": "전공(부전공)", "area": "전공코어"},
    ]
    t = completed_totals(rule, rows)
    assert (t["전공코어"], t["전공"]) == (3, 3)
    assert (t[SECOND + "전공코어"], t[SECOND + "전공"]) == (6, 6)
    planned = [Course("x", "BUS3008", "경영전략", 3, SECOND + "전공심화", (("MON", 1, 2),))]
    status = {g.category: g for g in GraduationChecker(rule).check(rows, planned)}
    assert status[SECOND + "전공심화"].planned == 3 and status["전공심화"].planned == 0
    assert status["졸업학점"].completed == 12  # 부전공 rows still count toward graduation credits


def test_double_major_with_department_that_has_no_double_major_values():
    semi = with_status(find_rule("반도체시스템공학과", 2024), 2024, second_major="경영학과")
    assert semi.category_credits["전공"] == 65 and any("복수전공이 안 되는" in u for u in semi.unverified)
    into = with_status(find_rule("소프트웨어학과", 2025), 2025, second_major="약학과")
    assert not any(k.startswith(SECOND) for k in into.category_credits)
    assert any("타 학과생 복수전공 불가" in u for u in into.unverified)


# ---------------------------------------------------------------- 편입생


def test_transfer_keeps_only_leadership_ge_and_drops_3pum():
    rule = with_status(find_rule("기계공학부", 2026), 2026, transfer=True)
    c = rule.category_credits
    assert c["성균인성·리더십"] == 2 and c["전공"] == 51
    assert not any(k in c for k in ("글로벌", "소통과사고", "기반교양", "DS기반", "인간/문화"))
    assert "GEDG001" not in rule.required_courses and rule.area_spread is None
    assert not any(code.startswith(("GED", "DASF")) for c in rule.choices for code in c.any_of)
    assert "EME2012" in rule.required_courses  # department (roadmap) required courses stay
    assert not any("3품 인증:" in x for x in rule.checks)
    assert any("전공 9학점" in x for x in rule.checks) and rule.status == ("편입생",)
    both = with_status(find_rule("소프트웨어학과", 2025), 2025, second_major="경영학과", transfer=True)
    assert both.status == ("복수전공 경영학과", "편입생") and SECOND + "전공" in both.category_credits


# ---------------------------------------------------------------- reading the status from the request


@pytest.mark.parametrize(
    "text, second, drop, transfer",
    [
        ("경영학과 복수전공이야", "경영학과", False, None),
        ("저 경영 복전해요", "경영학과", False, None),
        ("심리학과를 복수전공 중이고 편입생이에요", "심리학과", False, True),
        ("복수전공 포기했어", None, True, None),
        ("편입생 아니야", None, False, False),
        ("금요일 공강", None, False, None),
        ("글로벌 복수전공", None, False, None),  # ambiguous (글로벌리더·글로벌경제·글로벌경영 ...): not guessed
    ],
)
def test_status_phrases(text, second, drop, transfer):
    change = academic_status.parse(text)
    assert (change.second_major, change.drop_second_major, change.transfer) == (second, drop, transfer)


def test_gls_major_column_marks_second_major_rows():
    text = "\n".join(
        [
            "개인별 수강/취득 과목 리스트",
            "제1전공 전공 2024 1 학기 SWE2001 시스템프로그램 전공코어 3.0 A0",
            "복수전공 전공 2025 1 학기 BUS2003 마케팅관리 전공코어 3.0 A0",
            "제2전공 전공 2025 2 학기 BUS2006 재무관리 전공코어 3.0 B+",
        ]
    )
    cats = [r.category for r in gls.parse_text(text).rows]
    assert cats == ["전공", "전공(복수전공)", "전공(제2전공)"]


def test_second_major_courses_join_the_pool_labelled(monkeypatch):
    mine = [Course("1", "SWE1", "a", 3, "전공심화", (("MON", 1, 2),))]
    other = [
        Course("1", "SWE1", "a", 3, "전공심화", (("MON", 1, 2),)),  # already in the pool: kept once
        Course("9", "BUS9", "경영전략", 3, "전공코어", (("TUE", 1, 2),)),
        Course("8", "GEDW001", "글쓰기", 3, "소통과사고", (("WED", 1, 2),)),  # GE: not a second-major course
    ]
    monkeypatch.setattr(catalog_source, "available", lambda: True)
    monkeypatch.setattr(catalog_source, "load_pool", lambda dept: type("P", (), {"courses": other})())
    added = svc._second_major_courses(mine, "경영학과")
    assert [(c.code, c.category) for c in added] == [("BUS9", SECOND + "전공코어")]


def test_status_is_remembered_and_applied_end_to_end(real, tiny_catalog):
    gen(real, "warm")
    set_profile("dm", "소프트웨어학과", 2025)
    completed_store.replace_rows(
        "dm",
        [
            {"courseCode": "BUS2003", "courseName": "마케팅관리", "credits": 3, "category": "전공(복수전공)",
             "area": "전공코어", "semester": "2025-1", "source": "pdf"},
        ],
    )  # fmt: skip
    body = gen(real, "dm", "경영학과 복수전공이고 편입생이에요").json()
    assert body["status"] == "ok", body
    notes = body["parsedConditions"]["notes"]
    assert any(n.startswith("졸업요건 기준:") and "복수전공 경영학과 · 편입생" in n for n in notes)
    assert any("(graduation: status)" in n for n in notes)
    status = {g["category"]: g for g in body["plans"][0]["graduationStatus"]}
    assert status["전공"]["required"] == 38 and status[SECOND + "전공코어"]["completed"] == 3
    assert "글로벌" not in status and status["성균인성·리더십"]["required"] == 2
    assert store.get_status("dm") == {"secondMajor": "경영학과", "transfer": True}
    again = gen(real, "dm", "").json()["plans"][0]["graduationStatus"]  # remembered without repeating it
    assert any(g["category"] == SECOND + "전공" for g in again)
    gen(real, "dm", "복수전공 포기했어, 편입생 아니야")
    assert store.get_status("dm") == {"secondMajor": None, "transfer": False}


def test_track_student_gets_a_timetable(real, tiny_catalog):
    gen(real, "warm")
    set_profile("eng", "공학계열", 2026)
    body = gen(real, "eng").json()
    assert body["status"] == "ok", body
    status = {g["category"]: g for g in body["plans"][0]["graduationStatus"]}
    assert "전공" not in status and status["기반교양"]["required"] == 18 and status["졸업학점"]["required"] == 130
