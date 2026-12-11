"""Flow D (오늘 일정): saved draft timetable + imported .ics, per user, on the KST demo day. Synthetic data only."""

from datetime import date, datetime

import pytest

from app.campus_life.provider import KST
from app.campus_life.service import CampusLifeService
from app.features.chat.flows.base import FlowContext
from app.features.chat.flows.router import FlowRouter
from app.features.chat.flows.today import TodayFlow

MONDAY = date(2026, 12, 7)  # SWE-AI 월 09:00-10:15, SWE-DS 월 13:30-14:45 in the synthetic seed catalog

ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//campus-pilot//test//KO
BEGIN:VEVENT
UID:t-report
SUMMARY:[합성] 보고서 제출
DTSTART:20261207T145900Z
DTEND:20261207T145900Z
END:VEVENT
BEGIN:VEVENT
UID:t-hw2
SUMMARY:[합성] 자료구조 과제 2
DTSTART;TZID=Asia/Seoul:20261207T180000
END:VEVENT
BEGIN:VEVENT
UID:t-quiz
SUMMARY:[합성] 퀴즈
DTSTART;VALUE=DATE:20261207
DTEND;VALUE=DATE:20261208
END:VEVENT
BEGIN:VEVENT
UID:t-fair
SUMMARY:[합성] 동아리 박람회
DTSTART;VALUE=DATE:20261207
DTEND;VALUE=DATE:20261208
END:VEVENT
BEGIN:VEVENT
UID:t-lab
SUMMARY:[합성] 실험 레포트
DTSTART;TZID=Asia/Seoul:20261208T100000
END:VEVENT
END:VCALENDAR
""".encode()


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.features.memory import db

    monkeypatch.setenv("CP_DB", str(tmp_path / "today.db"))
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "none.db"))
    db.reset()
    service = CampusLifeService()
    flow = TodayFlow(service=service, now=lambda: datetime(2026, 12, 7, 8, 0, tzinfo=KST))
    yield service, flow
    db.reset()


def ctx(user="a", active=False, state=None, day=MONDAY):
    return FlowContext(user, "s1", day, active, {} if state is None else state, {})


def save_classes(user):
    from app.features.timetable.beta import BetaTimetableService

    timetable = BetaTimetableService()
    for course in ("SWE-AI", "SWE-DS"):
        assert "error" not in timetable.add(user, course)


def test_turn1_classes_and_deadlines_then_turn2_assignments_by_urgency(env):
    service, flow = env
    save_classes("a")
    service.import_ics("a", ICS)
    state: dict = {}
    first = flow.handle(ctx(state=state), "나 오늘 뭐 해야 해?")
    assert first.status == "answered"
    head = first.text.splitlines()[0]
    assert "수업 2개" in head and "마감 과제 3개" in head
    for title in ("인공지능개론", "자료구조개론", "보고서 제출", "자료구조 과제 2", "퀴즈", "동아리 박람회"):
        assert title in first.text
    assert "실험 레포트" not in first.text  # tomorrow
    assert "| 시간 | 일정 | 종류 |" in first.text
    assert first.text.index("09:00") < first.text.index("13:30") < first.text.index("18:00")
    assert first.deadline is None
    assert first.calls["llm"] == "none" and "campus_life.today" in first.calls["tools"]
    assert [url for _, url in first.sources] == ["app:/timetable", "app:/campus-life"]
    assert "알고리즘" not in first.text  # synthetic mock-provider events are not the user's
    assert state.get("date") == MONDAY.isoformat()

    second = flow.handle(ctx(active=True, state=state), "과제만 보여줘. 제일 급한 게 뭐야?")
    assert second.status == "answered"
    body = second.text
    assert "인공지능개론" not in body and "동아리 박람회" not in body
    order = [body.index(t) for t in ("자료구조 과제 2", "보고서 제출", "퀴즈")]
    assert order == sorted(order)
    assert "제일 급한" in body.splitlines()[0] and "자료구조 과제 2" in body.splitlines()[0]
    assert second.deadline == "2026-12-07"
    assert "실험 레포트" not in body


def test_all_day_item_never_gets_an_invented_time(env):
    service, flow = env
    service.import_ics("a", ICS)
    text = flow.handle(ctx(), "오늘 일정 알려줘").text
    quiz = next(line for line in text.splitlines() if "퀴즈" in line)
    fair = next(line for line in text.splitlines() if "동아리 박람회" in line)
    assert "시간 정보 없음" in quiz and "하루 종일" in fair
    for line in (quiz, fair):
        assert "00:00" not in line and "23:59" not in line


def test_deleted_imports_disappear(env):
    service, flow = env
    save_classes("a")
    service.import_ics("a", ICS)
    assert "보고서 제출" in flow.handle(ctx(), "오늘 할 일").text
    service.delete_imported("a")
    reply = flow.handle(ctx(), "오늘 할 일")
    assert "보고서 제출" not in reply.text and "퀴즈" not in reply.text
    assert "인공지능개론" in reply.text
    assert ".ics" in reply.text  # says the calendar is missing and where to add it
    assert [url for _, url in reply.sources] == ["app:/timetable"]


def test_empty_state_says_what_is_missing_without_fabricating(env):
    _, flow = env
    reply = flow.handle(ctx(), "오늘 수업 뭐 있어")
    assert reply.status == "held"
    assert "시간표" in reply.text and ".ics" in reply.text
    assert "|" not in reply.text and reply.sources == [] and reply.deadline is None
    followup = flow.handle(ctx(active=True, state={"date": MONDAY.isoformat()}), "과제만 보여줘")
    assert followup.status == "held" and ".ics" in followup.text and followup.deadline is None


def test_user_b_never_sees_user_a(env):
    service, flow = env
    save_classes("a")
    service.import_ics("a", ICS)
    reply = flow.handle(ctx(user="b"), "오늘 일정 알려줘")
    for title in ("인공지능개론", "보고서 제출", "퀴즈"):
        assert title not in reply.text
    assert reply.status == "held"
    assert (
        flow.handle(ctx(user="b", active=True, state={"date": MONDAY.isoformat()}), "제일 급한 게 뭐야?").deadline
        is None
    )


def test_no_assignment_today_points_to_next_one_and_tomorrow_followup(env):
    service, flow = env
    service.import_ics("a", ICS)
    sunday = date(2026, 12, 6)
    reply = flow.handle(ctx(active=True, state={"date": sunday.isoformat()}, day=sunday), "과제만")
    assert "마감인 과제는 없어요" in reply.text
    assert reply.text.index("자료구조 과제 2") < reply.text.index("보고서 제출") < reply.text.index("실험 레포트")
    assert reply.deadline == "2026-12-07"
    state = {"date": MONDAY.isoformat()}
    nxt = flow.handle(ctx(active=True, state=state), "내일은?")
    assert "실험 레포트" in nxt.text and "12월 8일" in nxt.text and "보고서 제출" not in nxt.text
    assert state["date"] == "2026-12-08"


@pytest.mark.parametrize(
    "text", ["나 오늘 뭐 해야 해?", "오늘 일정 알려줘", "오늘 할 일", "오늘 수업 뭐 있어", "오늘 마감인 과제 있어?"]
)
def test_starts_on_today_requests(text):
    assert TodayFlow().starts(text)


@pytest.mark.parametrize(
    "text",
    [
        "월요일 오전도 빼줘",
        "2학년 교양 위주로 시간표 짜줘",
        "오늘 올라온 장학 공지 있어?",
        "오늘 마감인 장학금 공지 알려줘",
        "과제만 보여줘",
        "제일 급한 게 뭐야?",
        "오늘 날씨 어때",
        "학식 오늘 뭐야",
    ],
)
def test_starts_is_strict(text):
    assert not TodayFlow().starts(text)


def test_new_conversation_does_not_treat_filter_as_followup(env):
    service, flow = env
    service.import_ics("a", ICS)
    assert flow.handle(ctx(active=False, state={}), "과제만 보여줘") is None
    assert flow.handle(ctx(active=True, state={"date": MONDAY.isoformat()}), "고마워 근데 졸업요건은?") is None


def test_through_router_new_chat_starts_empty(env, monkeypatch):
    service, flow = env
    service.import_ics("a", ICS)
    monkeypatch.setattr("app.features.chat.flows.router._today", lambda: MONDAY)
    router = FlowRouter([flow])
    assert router.handle("a", "s1", "나 오늘 뭐 해야 해?")[0] == "today"
    assert router.handle("a", "s1", "과제만 보여줘. 제일 급한 게 뭐야?")[1].deadline == "2026-12-07"
    assert router.handle("a", "s2", "과제만 보여줘") is None


@pytest.mark.parametrize(
    "text",
    [
        "나한테 맞는 장학금 있어?",
        "동아리 추천해줘",
        "월요일 오전도 빼줘",
        "졸업까지 몇 학점 남았어?",
        "장학금 마감 언제야?",
        "2학년 교양 위주로 시간표 짜줘",
    ],
)
def test_active_flow_passes_other_topics_and_changes_nothing(env, text):
    service, flow = env
    service.import_ics("a", ICS)
    state = {"date": MONDAY.isoformat()}
    assert flow.handle(ctx(active=True, state=state), text) is None
    assert state == {"date": MONDAY.isoformat()}
