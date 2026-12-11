"""Flow F: remaining requirements (rules.yaml, 2025 소프트웨어학과) -> priorities -> timetable hand-off.

Expected numbers are computed by hand from the official rule values in config/graduation/rules.yaml
(2025 학점이수표: 졸업 130, 전공코어 21, 전공 56, 소통과사고 4, DS기반 9 ...) and the synthetic transcript below.
"""

from datetime import date

import pytest

from app.features.chat.flows import graduation as F
from app.features.chat.flows.base import FlowContext, FlowReply

ROWS = [  # = scripts/e2e/synthetic-transcript.json (synthetic, 20 credits)
    {"courseCode": "DASF004", "courseName": "프로그래밍기초와실습", "credits": 3, "category": "DS기반", "area": "DS"},
    {"courseCode": "DASF008", "courseName": "데이터분석과AI기초", "credits": 3, "category": "DS기반", "area": "DS"},
    {"courseCode": "GEDG001", "courseName": "영어쓰기", "credits": 2, "category": "소통과사고", "area": "교양"},
    {"courseCode": "DASF003", "courseName": "공학컴퓨터프로그래밍", "credits": 3, "category": "DS기반", "area": "DS"},
    {"courseCode": "SWE2015", "courseName": "자료구조개론", "credits": 3, "category": "전공코어", "area": "전공"},
    {"courseCode": "SWE2001", "courseName": "시스템프로그램", "credits": 3, "category": "전공코어", "area": "전공"},
    {"courseCode": "SWE2026", "courseName": "문제해결", "credits": 3, "category": "전공", "area": "전공"},
]


class Sec:
    def __init__(self, day):
        self.schedule = ((day, 2, 3),)
        self.name = "x"


class StubPlanner:
    def __init__(self):
        self.primed = None

    def prime(self, user_id, key, *, required=()):
        self.primed = required

    def last_plan(self, user_id, key):
        return None


class StubTimetable:
    def __init__(self):
        self.planner = StubPlanner()
        self.texts = []

    def handle(self, ctx, text):
        self.texts.append(text)
        return FlowReply("기준 학기: 2026-2학기 개설 강좌\n후보 1안 ...", "answered", calls={"tools": []})


@pytest.fixture()
def env(monkeypatch):
    profile = {"department": "소프트웨어학과", "admissionYear": 2025}
    rows = list(ROWS)
    monkeypatch.setattr(F, "_profile", lambda u: dict(profile))
    monkeypatch.setattr(F, "_rows", lambda u: list(rows))
    monkeypatch.setattr(F, "_second_major", lambda u: None)
    monkeypatch.setattr(F, "_offered", lambda d: {"SWE2016": [Sec("MON")], "SWE3005": [Sec("THU")]})
    return profile, rows


def _ctx(state, active=True):
    return FlowContext("u", "s", date(2026, 12, 11), active, state, {})


def test_turn1_matches_the_hand_check(env):
    flow, st = F.GraduationFlow(StubTimetable()), {}
    assert flow.starts("나 지금까지 이 과목들 들었는데, 졸업까지 몇 학점 남았어?")
    r = flow.handle(_ctx(st, active=False), "나 지금까지 이 과목들 들었는데, 졸업까지 몇 학점 남았어?")
    assert r.status == "answered"
    assert "졸업까지 총 110학점 남았어요" in r.text and "졸업학점 130 중 20학점 이수" in r.text
    gaps = dict(st["summary"]["gaps"])
    assert gaps["전공코어"] == 15 and gaps["전공"] == 47 and gaps["전공심화"] == 33 and gaps["소통과사고"] == 2
    assert "DS기반" not in gaps  # 9/9 met
    assert "| 전공 합계(코어·심화·실험실습 포함) | 56 | 9 | 47 |" in r.text
    assert "부족분을 더해 총 잔여학점으로 보지 않았어요" in r.text
    assert "남은 필수과목: 알고리즘개론(SWE2016), 컴퓨터구조개론(SWE3005)" in r.text
    assert "전공 세부 구분(코어·심화)을 확인하지 못한 과목: 문제해결(3학점)" in r.text  # undetermined item
    assert "2025학번 소프트웨어학과" in r.text and r.sources[0][1].startswith("https://")


def test_unclassified_course_counts_only_in_the_total(env):
    _p, rows = env
    rows.append({"courseCode": "XYZ1001", "courseName": "특강", "credits": 2, "category": "일반선택", "area": ""})
    st = {}
    r = F.GraduationFlow(StubTimetable()).handle(_ctx(st, False), "졸업까지 몇 학점 남았어?")
    assert "졸업까지 총 108학점 남았어요" in r.text
    assert "분류를 확인하지 못한 이수 과목: 특강(2학점)" in r.text


def test_missing_profile_asks_only_for_it(env):
    profile, _rows = env
    profile.update(department=None, admissionYear=None)
    st = {}
    r = F.GraduationFlow(StubTimetable()).handle(_ctx(st, False), "졸업요건 남은 거 알려줘")
    assert r.status == "ask" and "입학년도" in r.text and "학과" in r.text
    r = F.GraduationFlow(StubTimetable()).handle(_ctx(st, False), "졸업까지 몇 학점 남았어? 2025학번 소프트웨어학과야")
    assert r.status == "answered" and "110학점" in r.text


def test_no_transcript_is_held_with_where_to_add_it(env):
    _p, rows = env
    rows.clear()
    r = F.GraduationFlow(StubTimetable()).handle(_ctx({}, False), "졸업까지 몇 학점 남았어?")
    assert r.status == "held" and "이수 내역" in r.text and r.sources[0][1] == "app:/timetable"


def test_priorities_then_pick_then_hand_off(env):
    tt = StubTimetable()
    flow, st = F.GraduationFlow(tt), {}
    flow.handle(_ctx(st, False), "졸업까지 몇 학점 남았어?")
    r = flow.handle(_ctx(st), "그럼 다음 학기에 뭘 먼저 들어야 해?")
    assert "다음 학기(2027-1)에는 알고리즘개론(SWE2016)부터" in r.text
    assert "2027-1학기 개설 자료는 아직 없어요" in r.text and "2026-2 개설 1개 분반(월)" in r.text
    r = flow.handle(_ctx(st), "그 과목은 꼭 넣고, 교양 위주로 15학점 짜줘. 금요일은 비우고 싶어.")
    assert r.status == "ask" and "알고리즘개론(SWE2016) / 컴퓨터구조개론(SWE3005)" in r.text
    assert "2026-2학기 개설 강좌를 기준으로" in r.text
    r = flow.handle(_ctx(st), "알고리즘개론으로 해줘")
    assert tt.planner.primed == (("SWE2016", "알고리즘개론"),)
    assert "금요일은 비우고 싶어" in tt.texts[-1] and "15학점" in tt.texts[-1]
    assert r.text.startswith("알고리즘개론(SWE2016)을 필수로 넣고, 2026-2학기 개설 강좌 기준")
    r = flow.handle(_ctx(st), "월요일 오전도 빼줘")  # timetable follow-up stays in this conversation
    assert r is not None and tt.texts[-1] == "월요일 오전도 빼줘"


def test_other_topics_are_not_mine(env):
    flow, st = F.GraduationFlow(StubTimetable()), {}
    flow.handle(_ctx(st, False), "졸업까지 몇 학점 남았어?")
    for text in ("나한테 맞는 장학금 있어?", "인사캠 농구 동아리 추천해줘", "나 오늘 뭐 해야 해?"):
        assert flow.handle(_ctx(st), text) is None
    assert flow.handle(_ctx({}, False), "그럼 다음 학기에 뭘 먼저 들어야 해?") is None  # new chat
