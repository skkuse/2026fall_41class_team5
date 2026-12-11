"""Flow W (이번 주): KST Mon–Sun range, my own items, verified student opportunities; next week kept apart.
Synthetic data only."""

from datetime import date, datetime

import pytest

from app.campus_life.provider import KST
from app.campus_life.service import CampusLifeService
from app.features.chat.flows.base import FlowContext
from app.features.chat.flows.today import TodayFlow
from app.features.chat.flows.week import WeekFlow, closing_text, week_of

FRIDAY = date(2026, 12, 11)

ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//campus-pilot//test//KO
BEGIN:VEVENT
UID:w-past
SUMMARY:[합성] 지난 과제
DTSTART;TZID=Asia/Seoul:20261208T180000
END:VEVENT
BEGIN:VEVENT
UID:w-sat
SUMMARY:[합성] 토요일 과제
DTSTART;TZID=Asia/Seoul:20261212T235900
END:VEVENT
BEGIN:VEVENT
UID:w-next
SUMMARY:[합성] 다음 주 시험
DTSTART;TZID=Asia/Seoul:20261214T100000
END:VEVENT
END:VCALENDAR
""".encode()


def notices(interests, now):
    def n(title, deadline, matched=()):
        return {"title": title, "url": f"https://www.skku.edu/n/{len(title)}", "deadline": deadline,
                "matchedInterests": list(matched)}  # fmt: skip

    return {
        "opportunities": [
            n("[학부생] AI 해커톤 참가자 모집 (~12/13)", "2026-12-13T23:59:00+09:00", ["ai_data"]),
            n("겨울학교 수강생 모집 (~12.14(월) 09:00까지)", "2026-12-14T09:00:00+09:00"),
            n("대학원생 연구 지원 모집 (~12/12)", "2026-12-12T23:59:00+09:00"),
            n("BK21 박사후연구원 모집 (~12/12)", "2026-12-12T23:59:00+09:00"),
            n("한참 뒤 모집 (~12/30)", "2026-12-30T23:59:00+09:00"),
            n("창업보육센터 신규 입주기업 모집(~12/17)", "2026-12-17T23:59:00+09:00"),
        ],
        "school": [],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    from app.features.memory import db

    monkeypatch.setenv("CP_DB", str(tmp_path / "week.db"))
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "none.db"))
    db.reset()
    service = CampusLifeService()
    today = TodayFlow(service=service, now=lambda: datetime(2026, 12, 11, 9, 0, tzinfo=KST))
    yield service, WeekFlow(today, notices=notices, interests=lambda u: ["ai_data"])
    db.reset()


def ctx(user="w"):
    return FlowContext(user_id=user, session_id="s", today=FRIDAY, active=False, state={}, shared={})


def test_week_is_monday_to_sunday():
    assert week_of(FRIDAY) == (date(2026, 12, 7), date(2026, 12, 13))
    assert week_of(date(2026, 12, 7)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert week_of(date(2026, 12, 13)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert week_of(date(2026, 12, 14)) == (date(2026, 12, 14), date(2026, 12, 20))


def test_routes_only_week_questions(env):
    _, flow = env
    assert flow.starts("이번 주에 뭐해야 해?") and flow.starts("이번주 할 일 정리해줘")
    assert not flow.starts("오늘 뭐 해야 돼?") and not flow.starts("이번 주 장학금 마감")


def test_week_answer(env):
    service, flow = env
    service.import_ics("w", ICS)
    reply = flow.handle(ctx(), "이번 주에 뭐해야 해?")
    text = reply.text
    assert reply.status == "answered"
    assert "12월 7일(월)–12월 13일(일)" in text
    assert "토요일 과제" in text and "지난 과제" not in text  # remaining items of this week only
    assert "다음 주 시험" not in text.split("**관심 분야 모집**")[0]
    assert "AI 해커톤" in text and "대상: 학부생" in text and "관심 분야(AI·데이터)와 관련" in text
    assert "12월 13일(일) (시간 미표기)" in text  # date-only title: no invented time
    next_week = text.split("**다음 주** 12월 14일(월)–12월 20일(일) 마감")[1]
    assert "겨울학교" in next_week and "12월 14일(월) 09:00" in next_week  # stated time kept
    assert "입주기업" not in text and "관심 분야와 직접 맞지는 않지만" in next_week
    assert "박사후연구원" not in text and "대학원생 연구" not in text and "한참 뒤" not in text
    urls = [u for _, u in reply.sources]
    assert len(urls) == len(set(urls))


def test_no_calendar_links_to_import(env):
    _, flow = env
    text = flow.handle(ctx("nobody"), "이번 주에 뭐해야 해?").text
    assert "[일정 가져오기](/campus-life)" in text


def test_closing_time_only_when_stated():
    when = datetime(2026, 12, 14, 9, 0, tzinfo=KST)
    assert closing_text(when, "모집 (~12.14(월) 09:00까지)") == "12월 14일(월) 09:00"
    assert closing_text(datetime(2026, 12, 14, 23, 59, tzinfo=KST), "모집 (~12/14)") == "12월 14일(월) (시간 미표기)"
