"""Cross-major flow: a named department wins over the profile, the conditions and candidates carry over in one
conversation, review evidence keeps its scope, no other department or synthetic data stands in for a missing one.
Synthetic catalog and stubbed review counts (no review text anywhere)."""

import sqlite3
from datetime import date

import pytest

from app.contracts import timetable as T
from app.contracts.common import Slot
from app.features.chat.flows import cross_major as flow_mod
from app.features.chat.flows.base import FlowContext
from app.features.chat.flows.cross_major import CrossMajorFlow
from app.features.memory import db
from app.features.reviews import service as reviews
from app.features.timetable import cross_major as X
from app.features.timetable import store
from app.features.timetable.models import Course

SCHEMA = """
CREATE TABLE courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT,
  professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL);
CREATE TABLE timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER,
  start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
CREATE TABLE categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
CREATE TABLE category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL, PRIMARY KEY(category_id, subject_id));
"""
# (subject_id, code, section, name, professor, lecture_id, day, start, end, department)
ROWS = [
    ("s1", "SWE2001", "41", "자료구조", "가교수", None, 0, "09:00", "10:15", "소프트웨어학과"),
    ("s2", "SWE2002", "41", "알고리즘", "나교수", None, 1, "09:00", "10:15", "소프트웨어학과"),
    ("b1", "BIZ2001", "01", "회계원리", "김교수", "L1", 2, "09:00", "10:15", "경영학과"),
    ("b2", "BIZ2001", "02", "회계원리", "이교수", None, 0, "09:00", "10:15", "경영학과"),  # Mon: clashes with s1
    ("b3", "BIZ2002", "01", "마케팅", "박교수", "L2", 3, "09:00", "10:15", "경영학과"),
    ("b4", "BIZ3001", "01", "재무관리", "최교수", None, 4, "09:00", "10:15", "경영학과"),
    ("b5", "BIZ3001", "02", "재무관리", "정교수", "L3", 4, "13:00", "14:15", "경영학과"),
    ("b6", "BIZ2003", "01", "조직행동", "한교수", None, 3, "13:00", "14:15", "경영학과"),
    ("f1", "FRE2001", "01", "프랑스어작문", "윤교수", "LF", 1, "13:00", "14:15", "프랑스어문학과"),
    ("f2", "FRE3001", "01", "프랑스문학사", "강교수", None, 4, "10:30", "11:45", "프랑스어문학과"),
]
STATS = {
    "L1": {"professor": "김교수", "review_count": 12, "first_semester": "2021-1", "latest_semester": "2026-2",
           "keyword_mentions": {"team_project": 7, "exam": 9, "attendance": 2},
           "rating_histogram": {"1": 1, "5": 11}},
    "L2": {"professor": "박교수", "review_count": 20, "first_semester": "2019-2", "latest_semester": "2026-1",
           "keyword_mentions": {"team_project": 1, "assignment": 6}, "rating_histogram": {"5": 20}},
    "LF": {"professor": "윤교수", "review_count": 9, "first_semester": "2022-1", "latest_semester": "2026-2",
           "keyword_mentions": {"exam": 4, "assignment": 6}, "rating_histogram": {"4": 9}},
    "L3": {"professor": "정교수", "review_count": 8, "first_semester": "2018-1", "latest_semester": "2022-2",
           "keyword_mentions": {"exam": 8}, "rating_histogram": {"1": 4, "5": 4}},
}  # fmt: skip
HOME = [
    Course("s1", "SWE2001", "자료구조", 7.5, "전공코어", (("MON", 1, 2),), section="41", times=(("MON", 540, 615),)),
    Course("s2", "SWE2002", "알고리즘", 7.5, "전공코어", (("TUE", 1, 2),), section="41", times=(("TUE", 540, 615),)),
]


def _catalog(path, extra_departments=("빈학과",)):  # noqa: ARG001
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    depts = {}
    for name in ("소프트웨어학과", "경영학과", "프랑스어문학과", *extra_departments):
        depts[name] = f"c{len(depts)}"
        con.execute("INSERT INTO categories VALUES (?,?,'fx')", (depts[name], name))
    for sid, code, sec, name, prof, lec, day, start, end, dept in ROWS:
        con.execute("INSERT OR IGNORE INTO courses VALUES (?,?,'fx')", (code, name))
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?,?,3,?,'fx')", (sid, code, f"{code}-{sec}", sec, name, prof, lec)
        )
        con.execute("INSERT INTO timeplaces VALUES (?,'1',?,'x',0,0,?,?,'33303','fx')", (sid, day, start, end))
        con.execute("INSERT INTO category_subjects VALUES (?,?,'fx')", (depts[dept], sid))
    con.commit()
    con.close()


class FakeService:
    def __init__(self):
        self.requests = []

    def generate(self, user_id, req, **_kw):
        self.requests.append(req)
        [tid] = store.replace_plans(user_id, req.semester, [object()], "2026-12-09T00:00:00+09:00")
        plan = T.TimetablePlan(
            timetableId=tid, totalCredits=req.conditions.minCredits, reason="r", graduationStatus=[],
            courses=[T.TimetableCourse(courseId=c.course_id, courseCode=c.code, section=c.section, courseName=c.name,
                                       credits=req.conditions.minCredits / len(HOME), category=c.category, reason="x",
                                       schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in c.schedule])
                     for c in HOME],
        )  # fmt: skip
        store.put_plan(user_id, tid, plan.model_dump_json())
        return T.TimetableResponse(status="ok", parsedConditions=T.ParsedConditions(), plans=[plan])

    def _pool(self, department, semester):
        return HOME, "real:fx", []


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    _catalog(tmp_path / "catalog.db")
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "catalog.db"))
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path / "private"))
    monkeypatch.setenv("CP_DB", str(tmp_path / "app.db"))
    db.reset()
    monkeypatch.setattr(reviews, "stats_for", lambda lid: STATS.get(lid))
    monkeypatch.setattr(flow_mod, "_profile_department", lambda _u: "소프트웨어학과")
    yield
    db.reset()


def ctx(state, active=False):
    return FlowContext("u", "s", date(2026, 12, 11), active, state, {})


def test_three_turns_keep_the_department_conditions_and_candidates():
    svc = FakeService()
    f, st = CrossMajorFlow(svc), {}
    q1 = "2학년이고 전공 위주로, 18학점 들으려고. 다른 경영학과 수업도 들을 수 있을까?"
    assert f.starts(q1)
    r1 = f.handle(ctx(st), q1)
    assert r1.calls["intent"] == "cross_major:plan" and svc.requests[0].conditions.minCredits == 15
    assert "[타과] 회계원리 (BIZ2001-01)" in r1.text and "[본전공] 자료구조" in r1.text  # BIZ2001-02 clashes (Mon)
    assert "타과 수강 제한 미확인" in r1.text and "확인된 규칙이 없어" in r1.text
    stored = T.TimetablePlan.model_validate_json(store.get_plan("u", st["plan"]["id"])[0])
    assert [c.category for c in stored.courses][-1] == "타과 · 경영학과" and stored.totalCredits == 18
    assert r1.sources[0][1].startswith("real:") and "synthetic" not in str(r1.sources)

    r2 = f.handle(ctx(st, True), "경영학과 수업을 듣고 싶어")
    assert r2.calls["intent"] == "cross_major" and r2.calls["profileDepartment"] == "소프트웨어학과"
    assert "자료구조" not in r2.text and "BIZ2001-01" in r2.text and "BIZ2003-01" in r2.text
    assert "2학년 · 18학점" in r2.text  # earlier conditions kept for the next plan

    r3 = f.handle(ctx(st, True), "강의평 좀 확인할 수 있을까?")
    assert r3.calls["intent"] == "cross_major:reviews"
    assert "동일 과목·교수 후기 12건(2021-1~2026-2) 중 팀 프로젝트 7건" in r3.text and "출석 2건" in r3.text
    assert "다른 교수 후기(과목 참고, 이 분반 판단에는 쓰지 않음): 정교수 8건" in r3.text  # BIZ3001-01
    assert "후기 미확보 (낮은 평가라는 뜻이 아니에요)" in r3.text  # BIZ2003-01


def test_named_section_only_and_follow_up_after_leaving():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "경영학과 수업을 듣고 싶어")
    one = f.handle(ctx(st, True), "마케팅 강의평 보여줘")
    assert "마케팅" in one.text and "회계원리" not in one.text and one.text.startswith("선택한 분반")
    again = f.handle(ctx(st, True), "그 수업들 강의평 보여줘")
    assert again.calls["candidates"] == 4


def test_standalone_department_question_uses_that_department_not_the_profile():
    r = CrossMajorFlow(FakeService()).handle(ctx({}), "경영학과 수업을 듣고 싶어")
    assert r.calls["department"] == "경영학과" and "SWE" not in r.text and "앞서 말한 조건" not in r.text


def test_review_request_without_candidates_explains_and_asks_for_a_course():
    f = CrossMajorFlow(FakeService())
    assert f.starts("강의평 좀 확인할 수 있을까?")
    r = f.handle(ctx({}), "강의평 좀 확인할 수 있을까?")
    assert r.status == "ask" and "과목명이나 학수번호" in r.text


def test_department_without_sections_never_falls_back():
    r = CrossMajorFlow(FakeService()).handle(ctx({}), "빈학과 수업 듣고 싶어")
    assert "빈학과 개설 분반을 확인하지 못했어요" in r.text and "BIZ" not in r.text and "SWE" not in r.text


def test_missing_catalog_is_held_not_synthetic(monkeypatch, tmp_path):
    f, st = CrossMajorFlow(FakeService()), {"dept": "경영학과"}
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "missing.db"))
    r = f.handle(ctx(st, True), "경영학과 수업을 듣고 싶어")
    assert r.status == "held" and "합성 자료로 대신 추천하지 않아요" in r.text


def test_team_swap_picks_comparable_lower_share_and_shows_before_after():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "2학년, 18학점으로 경영학과 수업도 넣어줘")
    first = st["plan"]["id"]
    r = f.handle(ctx(st, True), "팀플 적은 경영학과 수업으로 바꿔줘")
    assert r.calls["intent"] == "cross_major:swap"
    assert "교체 전: 회계원리 (BIZ2001-01)" in r.text and "팀 프로젝트 언급 12건 중 7건(58%)" in r.text
    # 재무관리-02 (0/8) beats 마케팅 (1/20); its old-only evidence is said, not hidden
    assert "교체 후: 재무관리 (BIZ3001-02)" in r.text and "8건 중 0건(0%)" in r.text
    assert "최근 학기(2025-1 이후) 후기는 없어요" in r.text and "평가가 갈려요" in r.text
    assert "시간 충돌: 없음" in r.text and "학점: 18 → 18 (변화 없음)" in r.text
    assert st["plan"]["id"] != first and store.get_plan("u", first) is not None  # the old plan stays


def test_team_swap_without_comparable_evidence_does_not_swap(monkeypatch):
    monkeypatch.setattr(reviews, "stats_for", lambda lid: {**STATS[lid], "review_count": 3} if lid in STATS else None)
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "2학년, 18학점으로 경영학과 수업도 넣어줘")
    r = f.handle(ctx(st, True), "팀플 적은 경영학과 수업으로 바꿔줘")
    assert "비교할 수 없어요" in r.text and "바꾸지 않았어요" in r.text


def test_own_department_and_unrelated_turns_are_left_to_others():
    f = CrossMajorFlow(FakeService())
    assert f.handle(ctx({}), "소프트웨어학과 수업 추천해줘") is None
    st = {}
    f.handle(ctx(st), "경영학과 수업을 듣고 싶어")
    assert f.handle(ctx(st, True), "오늘 일정 알려줘") is None


def test_find_department_prefers_the_longest_name_and_skips_own():
    names = ("경영학과", "글로벌경영학과", "소프트웨어학과", "통계학과")
    assert X.find_department("글로벌경영학과 수업", names=names) == "글로벌경영학과"
    assert X.find_department("경영학 수업 들을래", names=names) == "경영학과"
    assert X.find_department("소프트웨어학과 수업", "소프트웨어학과", names) is None
    assert X.find_department("인공지능 수업", names=names) is None


# ---- department switching ---------------------------------------------------------------------------------------


def _first_plan_dept(f, st, text):
    r = f.handle(ctx(st, bool(st)), text)
    stored = T.TimetablePlan.model_validate_json(store.get_plan("u", st["plan"]["id"])[0]) if st.get("plan") else None
    return r, stored


def _other_depts(plan):
    return {c.category.split(" · ")[-1] for c in plan.courses if c.category.startswith(("타과", "2전공"))}


def test_switching_department_replaces_the_earlier_one_and_keeps_conditions():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "2학년이고 전공 위주로, 18학점 들으려고. 다른 경영학과 수업도 들을 수 있을까?")
    assert st["depts"] == ["경영학과"]
    r, plan = _first_plan_dept(f, st, "프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    assert st["depts"] == ["프랑스어문학과"] and _other_depts(plan) == {"프랑스어문학과"}  # 경영학과 not reused
    assert "프랑스어문학과 과목 포함" in r.text and "BIZ" not in r.text and "FRE2001" in r.text
    assert "2학년" in r.text and plan.totalCredits == 18  # earlier 2학년·18학점 carried over
    back, plan2 = _first_plan_dept(f, st, "경영학과 과목 넣어서 18학점 시간표 짜줘")
    assert _other_depts(plan2) == {"경영학과"} and "FRE" not in back.text  # reverse direction


def test_an_alias_is_understood_and_said_not_silently_replaced():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "경영학과 수업을 듣고 싶어")
    r, plan = _first_plan_dept(f, st, "프랑스문학과 과목 넣어서 18학점 시간표 짜줘")
    assert "프랑스문학과 → 프랑스어문학과로 이해했어요" in r.text and _other_depts(plan) == {"프랑스어문학과"}


def test_unknown_department_asks_and_never_reuses_the_previous_one():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "경영학과 수업을 듣고 싶어")
    r = f.handle(ctx(st, True), "없는학과 과목 넣어서 18학점 시간표 짜줘")
    assert r.status == "ask" and r.calls["state"] == "department_unknown"
    assert "찾지 못했어요" in r.text and "BIZ" not in r.text and "합성 과목으로 대신 채우지 않았어요" in r.text
    assert st["depts"] == ["경영학과"] and st.get("plan") is None  # nothing planned, earlier target untouched


def test_adding_a_department_keeps_both_and_both_are_in_the_plan():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    r, plan = _first_plan_dept(f, st, "경영학과도 같이 넣어줘")
    assert st["depts"] == ["프랑스어문학과", "경영학과"] and _other_depts(plan) == {"프랑스어문학과", "경영학과"}
    assert plan.totalCredits == 18 and "프랑스어문학과 · 경영학과 과목 포함" in r.text


def test_two_departments_in_one_message_and_a_fresh_conversation():
    f, st = CrossMajorFlow(FakeService()), {}
    f.handle(ctx(st), "경영학과랑 프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    assert st["depts"] == ["경영학과", "프랑스어문학과"]
    f2, st2 = CrossMajorFlow(FakeService()), {}
    assert f2.starts("프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    r, plan = _first_plan_dept(f2, st2, "프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    assert _other_depts(plan) == {"프랑스어문학과"} and "경영" not in r.text


def test_registered_second_major_is_labelled_2전공(monkeypatch):
    monkeypatch.setattr(flow_mod, "_second_major", lambda _u: "프랑스어문학")
    f, st = CrossMajorFlow(FakeService()), {}
    r, plan = _first_plan_dept(f, st, "프랑스어문학과 과목 넣어서 18학점 시간표 짜줘")
    assert "[2전공] 프랑스어작문" in r.text and plan.courses[-1].category == "2전공 · 프랑스어문학과"
    assert "2전공으로 등록된 학과" in r.text and "수강 제한 미확인" in r.text and "졸업요건" in r.text


def test_no_fitting_combination_is_told_apart_from_missing_sections():
    f, st = CrossMajorFlow(FakeService()), {}
    r = f.handle(ctx(st), "빈학과 과목 넣어서 18학점 시간표 짜줘")
    assert r.calls["state"] == "no_sections" and "확인하지 못했어요" in r.text and "바꿀 수 있는 것" in r.text
    r = f.handle(ctx({}), "프랑스어문학과 과목 넣어서 40학점 시간표 짜줘")
    assert r.calls["state"] == "no_credit_room" and "최대(24학점)" in r.text


def test_shared_college_prefixes_are_not_the_departments_own_courses(tmp_path, monkeypatch):
    path = tmp_path / "shared.db"
    _catalog(path)
    con = sqlite3.connect(path)
    cid = con.execute("SELECT category_id FROM categories WHERE category_name='프랑스어문학과'").fetchone()[0]
    con.execute("INSERT INTO sections VALUES ('x1','CLA2007','CLA2007-01','01','문과대학전공탐색','김호',2,NULL,'fx')")
    con.execute("INSERT INTO timeplaces VALUES ('x1','1',2,'x',0,0,'18:00','19:50','31406','fx')")
    con.execute("INSERT INTO category_subjects VALUES (?,'x1','fx')", (cid,))
    for i in range(X.SHARED_PREFIX_DEPARTMENTS):  # the same prefix is listed under many departments
        con.execute("INSERT INTO categories VALUES (?,?, 'fx')", (f"z{i}", f"가상학과{i}"))
        con.execute("INSERT INTO category_subjects VALUES (?,'x1','fx')", (f"z{i}",))
    con.commit()
    con.close()
    monkeypatch.setenv("CP_CATALOG_DB", str(path))
    found, listed = X.sections("프랑스어문학과")
    assert {c.code for c in found} == {"FRE2001", "FRE3001"} and listed == 3


def _from_timetable(**conditions):
    return {"conditions": {"credits": 18.0, "year": 3, "free_days": (), "avoid_slots": (), "codes": (), **conditions}}


def _ask_with(shared, text, state=None):
    svc = FakeService()
    c = FlowContext("u", "s", date(2026, 12, 11), False, {} if state is None else state, shared)
    return svc, CrossMajorFlow(svc).handle(c, text)


def test_conditions_from_the_timetable_talk_carry_over_and_two_courses_mean_two():
    shared = _from_timetable(free_days=("WED",), codes=(("SWE2001", "자료구조"), ("SWE9999", "컴퓨터구조")))
    svc, r = _ask_with(shared, "프랑스어문학과 수업 두 과목 넣어줄 수 있을까?")
    assert r.calls["intent"] == "cross_major:plan"
    assert svc.requests[0].conditions.freeDays == ["WED"] and svc.requests[0].conditions.minCredits == 12
    assert "FRE2001-01" in r.text and "FRE3001-01" in r.text and "18학점" in r.text
    assert "3학년" in r.text and "수요일 공강" in r.text and "수요일 비어 있음" in r.text
    assert "빠진 과목: 컴퓨터구조" in r.text  # say what the new plan dropped
    plan = T.TimetablePlan.model_validate_json(store.get_plan("u", shared["plan"]["id"])[0])
    assert [c.courseCode[:3] for c in plan.courses].count("FRE") == 2 and plan.totalCredits == 18


def test_free_day_is_kept_for_the_other_department_too():
    shared = _from_timetable(free_days=("FRI",))
    _svc, two = _ask_with(shared, "프랑스어문학과 수업 두 과목 넣어줄 수 있을까?")
    assert two.calls["state"] == "no_combination" and "금요일" in two.text and "FRE3001" not in two.text
    _svc, one = _ask_with(shared, "프랑스어문학과 수업 한 과목 넣어줄 수 있을까?")
    assert "FRE2001-01" in one.text and "FRE3001" not in one.text and "18학점" in one.text


def test_free_day_said_in_the_same_message_is_applied():
    svc, r = _ask_with({}, "18학점, 금요일 공강으로 프랑스어문학과 한 과목 넣어줘")
    assert svc.requests[0].conditions.freeDays == ["FRI"] and "FRE3001" not in r.text
