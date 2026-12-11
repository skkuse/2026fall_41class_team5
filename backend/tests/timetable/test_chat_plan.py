"""Conversational timetable design (chat_plan): ask -> generate -> verify -> follow-up, per conversation key.

Catalog = a synthetic fixture DB (no real data); LLM = none (rule path) or an injected fake via llm.use_client().
"""

import sqlite3

import pytest

from app.errors import ApiError
from app.fakes import state
from app.features.memory import db
from app.features.timetable import llm
from app.features.timetable.chat_plan import PlanReply, TimetableChatPlanner

SCHEMA = """
CREATE TABLE courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT, professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL);
CREATE TABLE timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER, start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
CREATE TABLE categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
CREATE TABLE category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL, PRIMARY KEY(category_id, subject_id));
"""

# (subject_id, course_code, name, credit, [(day 0=MON, start, end)], in_department)
SECTIONS = [
    ("m1", "TST2001", "자료구조", 3, [(0, "09:00", "10:15"), (2, "09:00", "10:15")], True),
    ("m2", "TST2002", "알고리즘", 3, [(1, "13:30", "14:45"), (3, "13:30", "14:45")], True),
    ("g1", "GEDH001", "철학과인간", 3, [(0, "10:30", "11:45"), (2, "10:30", "11:45")], False),
    ("g2", "GEDS002", "현대사회와역사", 3, [(1, "09:00", "10:15"), (3, "09:00", "10:15")], False),
    ("g3", "GEDN003", "과학기술과사회", 3, [(0, "15:00", "16:15"), (2, "15:00", "16:15")], False),
    ("g4", "GEDW004", "글쓰기", 3, [(1, "15:00", "16:15"), (3, "15:00", "16:15")], False),
    ("g5", "GEDG005", "글로벌영어", 3, [(4, "09:00", "11:45")], False),
    ("g6", "GEDC006", "리더십", 3, [(0, "16:30", "17:45"), (2, "16:30", "17:45")], False),
    ("g7", "GEDT007", "창의적사고", 3, [(1, "10:30", "11:45"), (3, "10:30", "11:45")], False),
]
ALL_CODES = {s[1] for s in SECTIONS}
USER = "chat-plan-user"


@pytest.fixture()
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    src = "fixture_chatplan"
    con.execute("INSERT INTO categories VALUES ('c1','소프트웨어학과',?)", (src,))
    for sid, code, name, credit, blocks, dept in SECTIONS:
        con.execute("INSERT INTO courses VALUES (?,?,?)", (code, name, src))
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, code, f"{code}-01", "01", name, "교수A", credit, None, src),
        )
        for seq, (day, start, end) in enumerate(blocks, 1):
            con.execute(
                "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
                (sid, str(seq), day, "x", 0, 0, start, end, "101", src),
            )
        if dept:
            con.execute("INSERT INTO category_subjects VALUES ('c1',?,?)", (sid, src))
    con.commit()
    con.close()
    monkeypatch.setenv("CP_CATALOG_DB", str(path))
    return path


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "t.sqlite"))
    db.reset()
    state.get(USER).profile["residence"] = "commute"
    yield
    db.reset()


def _run(planner: TimetableChatPlanner, turns: list[str], key: str = "conv-1") -> list[PlanReply | None]:
    return [planner.handle(USER, key, t) for t in turns]


TURNS = ["나 오늘 시간표 짜야 돼", "2학년이고 교양 위주로", "15학점, 금요일 공강", "월요일 오전도 빼줘"]


def _assert_plans_respect(reply: PlanReply, *, free: set[str], avoid_mon_morning: bool) -> None:
    assert reply.plans, reply.text
    for plan in reply.plans:
        assert plan.total_credits == 15
        assert sum(c.credits for c in plan.courses) == plan.total_credits
        assert {c.code for c in plan.courses} <= ALL_CODES  # only real catalog rows, nothing invented
        assert all(plan.checks.values()), plan.checks
        for c in plan.courses:
            for day, start, _end in c.slots:
                assert day not in free
                if avoid_mon_morning:
                    assert not (day == "MON" and start < 12 * 60)


def test_four_turn_flow_rule_path(catalog):
    planner = TimetableChatPlanner()
    with llm.use_client(None):
        r1, r2, r3, r4 = _run(planner, TURNS)

    # 1: intent recognised, one short question, no generator call
    assert r1 is not None and r1.status == "ask" and not r1.plans
    assert all(w in r1.text for w in ("학년", "교양", "학점", "요일"))
    assert r1.calls["generator"]["ran"] is False and r1.calls["conditions"]["mode"] == "rule:llm_off"

    # 2: year + focus stored, credits still missing -> ask (no generator)
    assert r2 is not None and r2.status == "ask" and "학점" in r2.text
    assert r2.calls["generator"]["ran"] is False
    assert planner.state(USER, "conv-1").year == 2 and planner.state(USER, "conv-1").focus == "교양"

    # 3: sufficient -> generator ran, verified candidates only
    assert r3 is not None and r3.status == "answered", r3.text
    assert r3.calls["generator"]["ran"] is True and r3.calls["generator"]["status"] == "ok"
    assert r3.calls["verifier"]["passed"] == len(r3.plans) >= 1
    _assert_plans_respect(r3, free={"FRI"}, avoid_mon_morning=False)
    best = r3.plans[0]
    assert best.ge_share >= max(p.ge_share for p in r3.plans)  # 교양 위주 -> highest 교양 share first
    assert best.ge_credits >= 9
    assert "교양" in r3.text and "금" in r3.text and "15학점" in r3.text
    assert "시간 겹침 없음" in r3.text
    assert any(c.kind == "교양" for c in best.courses)
    assert any(src for _title, src in r3.sources if src.startswith("real:"))

    # 4: follow-up keeps everything and adds Monday morning
    st = planner.state(USER, "conv-1")
    assert (st.year, st.focus, st.min_credits, st.max_credits, st.free_days) == (2, "교양", 15, 15, ("FRI",))
    assert ("MON", 1, 2) in st.avoid_slots
    assert r4 is not None and r4.status == "answered", r4.text
    _assert_plans_respect(r4, free={"FRI"}, avoid_mon_morning=True)
    assert "월요일 오전" in r4.text and "바뀐" in r4.text


def test_llm_path_with_fake_client(catalog):
    class FakeLLM:
        name = "fake-llm"

        def __init__(self):
            self.calls = 0

        def chat_json(self, system, user):
            self.calls += 1
            if "15학점" in user:
                # LLM also invents a TUE free day that the text never mentions -> must be dropped by verify().
                return {"freeDays": ["FRI", "TUE"], "minCredits": 15, "maxCredits": 15}
            if "월요일 오전" in user:
                # Wrongly proposes MON as a free day; code keeps it as a morning exclusion only.
                return {"freeDays": ["MON"], "avoidSlots": [{"day": "MON", "startPeriod": 1, "endPeriod": 2}]}
            return {}

        def embed(self, texts):
            return None

    fake = FakeLLM()
    planner = TimetableChatPlanner()
    with llm.use_client(fake):
        replies = _run(planner, TURNS)
    assert fake.calls >= 4
    r3, r4 = replies[2], replies[3]
    assert r3.calls["conditions"]["mode"] == "llm"
    assert planner.state(USER, "conv-1").free_days == ("FRI",)
    _assert_plans_respect(r3, free={"FRI"}, avoid_mon_morning=False)
    _assert_plans_respect(r4, free={"FRI"}, avoid_mon_morning=True)
    assert "MON" not in planner.state(USER, "conv-1").free_days


def test_new_conversation_key_starts_empty(catalog):
    planner = TimetableChatPlanner()
    _run(planner, TURNS[:3])
    other = planner.handle(USER, "conv-2", "15학점, 금요일 공강")
    assert other is not None and other.status == "ask" and not other.plans  # asks; conv-1's conditions not used
    assert not planner.state(USER, "conv-2").active
    fresh = planner.handle(USER, "conv-2", "시간표 추천해줘")
    assert fresh is not None and fresh.status == "ask"
    assert planner.state(USER, "conv-2").year is None and planner.state(USER, "conv-2").min_credits is None
    # other users never see this user's state
    leaked = planner.handle("someone-else", "conv-1", "월요일 오전도 빼줘")
    assert leaked is not None and leaked.status == "ask" and not leaked.plans
    assert not planner.state("someone-else", "conv-1").active


def test_greeting_and_unrelated_mid_conversation_are_not_mine(catalog):
    planner = TimetableChatPlanner()
    _run(planner, TURNS[:3])
    before = planner.state(USER, "conv-1")
    for text in ("안녕", "고마워!", "도서관 몇 시까지 열어?", "졸업 학점 몇 학점이야?"):
        assert planner.handle(USER, "conv-1", text) is None, text
    assert planner.state(USER, "conv-1") == before
    r4 = planner.handle(USER, "conv-1", "월요일 오전도 빼줘")
    assert r4 is not None and r4.status == "answered"
    _assert_plans_respect(r4, free={"FRI"}, avoid_mon_morning=True)


def test_no_candidate_uses_relax_suggestions(catalog):
    planner = TimetableChatPlanner()
    reply = _run(planner, ["시간표 짜줘", "2학년 교양 위주, 24학점, 금요일 공강, 월요일 오전 빼줘"])[-1]
    assert reply is not None and reply.status == "answered" and not reply.plans
    assert "후보가 없어요" in reply.text and "학점" in reply.text
    assert reply.calls["generator"]["status"] == "infeasible"
    # state stays, a relaxed follow-up works
    ok = planner.handle(USER, "conv-1", "15학점으로 해줘")
    assert ok is not None and ok.status == "answered" and ok.plans
    st = planner.state(USER, "conv-1")
    assert (st.min_credits, st.free_days, st.focus) == (15, ("FRI",), "교양") and st.avoid_slots


def test_relax_followups_clear_only_that_condition(catalog):
    planner = TimetableChatPlanner()
    _run(planner, [*TURNS, "피할 시간 비워줘"])
    st = planner.state(USER, "conv-1")
    assert st.avoid_slots == () and st.free_days == ("FRI",) and st.min_credits == 15
    reply = planner.handle(USER, "conv-1", "공강 빼고 만들어줘")
    assert reply is not None and reply.status == "answered"
    st = planner.state(USER, "conv-1")
    assert st.free_days == () and (st.year, st.focus, st.min_credits) == (2, "교양", 15)
    assert "금요일 공강 해제" in reply.text


def test_rule_parser_units():
    from app.features.timetable.chat_plan import _rule_delta

    d = _rule_delta("15~18학점, 월 공강, 오후 수업 싫어")
    assert d.credits == ("range", 15, 18) and d.free_add == ("MON",)
    assert _rule_delta("오후 수업 싫어").avoid_add == tuple((day, 3, 6) for day in ("MON", "TUE", "WED", "THU", "FRI"))
    assert _rule_delta("18학점 이하로").credits == ("max", 18, None)
    assert _rule_delta("전공보다 교양 위주로").focus == "교양"
    assert _rule_delta("수업 몇 개 들어?").empty()  # bare '수' is not Wednesday


def test_catalog_missing_is_held_with_needed_data(no_catalog):
    planner = TimetableChatPlanner()
    reply = _run(planner, ["시간표 짜줘", "2학년 교양 위주로 15학점"])[-1]
    assert reply is not None and reply.status == "held" and not reply.plans
    assert "카탈로그" in reply.text and "catalog.db" in reply.text


def test_catalog_missing_demo_allowed_is_labelled(no_catalog):
    planner = TimetableChatPlanner(allow_demo=True)
    reply = _run(planner, ["시간표 짜줘", "2학년 교양 위주로 12학점"])[-1]
    assert reply is not None and reply.status == "answered" and reply.plans
    assert "데모" in reply.text
    assert ("강의 카탈로그", "synthetic") in reply.sources


def test_completed_courses_required_409_is_held(catalog):
    class Raising:
        def generate(self, user_id, req, *, prefer_general=False):
            raise ApiError(409, "COMPLETED_COURSES_REQUIRED", "이수 내역이 필요해요.")

    planner = TimetableChatPlanner(service=Raising())
    reply = _run(planner, ["시간표 짜줘", "교양 위주로 15학점"])[-1]
    assert reply is not None and reply.status == "held"
    assert "이수 내역" in reply.text
    assert reply.calls["generator"]["status"] == "error:COMPLETED_COURSES_REQUIRED"


def test_missing_residence_asks_then_continues(catalog):
    state.get(USER).profile["residence"] = None
    planner = TimetableChatPlanner()
    reply = _run(planner, ["시간표 짜줘", "교양 위주로 15학점"])[-1]
    assert reply is not None and reply.status == "ask" and "통학" in reply.text
    ok = planner.handle(USER, "conv-1", "통학이야")
    assert ok is not None and ok.status == "answered" and ok.plans


def test_calls_trace_has_no_user_text(catalog):
    planner = TimetableChatPlanner()
    replies = _run(planner, TURNS)
    for r in replies:
        blob = repr(r.calls)
        assert USER not in blob and "월요일" not in blob and "교양 위주" not in blob


def test_store_is_bounded():
    planner = TimetableChatPlanner(max_conversations=2)
    for key in ("a", "b", "c"):
        planner.handle(USER, key, "시간표 짜줘")
    assert planner.state(USER, "a").year is None and len(planner) == 2


class _NeverCalled:
    def generate(self, user_id, req, *, prefer_general=False):  # pragma: no cover - must not run
        raise AssertionError("generator must not run without conditions")


def test_a_change_in_a_new_conversation_asks_instead_of_reusing_conditions():
    planner = TimetableChatPlanner(service=_NeverCalled())
    reply = planner.handle("u", "fresh", "월요일 오전도 빼줘")
    assert reply is not None and reply.status == "ask" and "이어받지 않아요" in reply.text
    assert not planner.state("u", "fresh").active


def test_paraphrased_free_day_is_read(catalog):
    replies = _run(TimetableChatPlanner(), ["시간표 짜줘", "교양 위주로", "금욜 빼고 15학점쯤"])
    last = replies[-1]
    assert last.status == "answered" and "금요일 공강" in last.text
    assert all(d != "FRI" for p in last.plans for c in p.courses for d, _s, _e in c.slots)


def test_primed_required_course_is_in_every_plan(catalog):
    planner = TimetableChatPlanner()
    planner.prime(USER, "grad", required=(("TST2002", "알고리즘"),))
    reply = planner.handle(USER, "grad", "교양 위주로 15학점 짜줘. 금요일은 비우고 싶어.")
    assert reply.status == "answered", reply.text
    assert "알고리즘(TST2002) 필수 포함" in reply.text
    assert reply.plans and all("TST2002" in {c.code for c in p.courses} for p in reply.plans)
    assert all(p.checks["required"] for p in reply.plans)


def test_required_course_blocked_by_free_days_asks_which_condition_to_change(catalog):
    planner = TimetableChatPlanner()
    planner.prime(USER, "grad", required=(("TST2002", "알고리즘"),))
    reply = planner.handle(USER, "grad", "교양 위주로 15학점, 화요일 목요일 공강")
    assert "알고리즘(TST2002)의 모든 분반이 화·목요일" in reply.text
    assert "어떤 조건을 바꿀까요?" in reply.text


def test_demo_request_starts_and_keeps_required_and_review_preference():
    from app.features.timetable.chat_plan import _START, ChatPlanState, _apply, _rule_delta, _summary

    text = "전공필수는 고정하고 금요일 공강으로 짜줘. 팀플 부담이 적으면 좋겠어"
    assert _START.search(text)
    st = _apply(ChatPlanState(), _rule_delta(text))
    assert st.fix_required and st.free_days == ("FRI",)
    assert any("팀플" in p for p in st.review_phrases)
    assert "전공필수 고정" in _summary(st) and "팀플 적은 수업 선호" in _summary(st)
    # a later turn without those words keeps them
    st2 = _apply(st, _rule_delta("전공 위주로 15학점"))
    assert st2.fix_required and st2.review_phrases == st.review_phrases and st2.min_credits == 15


def test_only_review_phrases_reach_the_generator_text():
    from app.features.timetable.chat_plan import ChatPlanState, TimetableChatPlanner

    planner = TimetableChatPlanner.__new__(TimetableChatPlanner)
    planner._semester = "2026-2"
    req = planner._request(ChatPlanState(review_phrases=("팀플 부담이 적",), free_days=("FRI",)))
    assert req.request == "팀플 부담이 적" and req.conditions.freeDays == ["FRI"]
