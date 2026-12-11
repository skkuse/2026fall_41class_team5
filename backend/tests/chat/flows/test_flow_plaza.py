"""Plaza flow: free-time meetups from my own classes; a study meetup is a draft until confirmed."""

from datetime import date

from app.features.chat.flows.base import FlowContext
from app.features.chat.flows.plaza import PlazaFlow, match_course

FRI = date(2026, 12, 11)
COURSES = [
    {"code": "SWE3002", "name": "소프트웨어공학개론", "times": [{"day": "금", "start": "12:00", "end": "14:45"}]},
    {"code": "SWE3011", "name": "인공지능개론", "times": [{"day": "금", "start": "15:00", "end": "16:50"}]},
]


class FakeSocial:
    def __init__(self, meetups=()):
        self.meetups, self.created = list(meetups), []

    def lounge(self, user_id, interest, exchange, campus):
        return {"profiles": [], "meetups": self.meetups}

    def create_meetup(self, user_id, body):
        self.created.append(body)
        return {**body, "meetupId": "m-new"}


def meetup(title, time, fits, campus="자연과학", **kw):
    return {"meetupId": title, "title": title, "date": FRI.isoformat(), "time": time, "campus": campus,
            "capacity": 4, "acceptedCount": 1, "durationMinutes": 60, "place": "", "fitsMyFreeTime": fits,
            "isPast": False, "isMine": False, "sameClass": False, "courseCode": None, **kw}  # fmt: skip


def ctx(state=None, active=False):
    return FlowContext("u", "s", FRI, active, state if state is not None else {}, {})


def flow(social, courses=COURSES):
    return PlazaFlow(social=social, draft=lambda u: courses, campus_of=lambda u: "자연과학")


def test_free_now_lists_only_fitting_meetups_on_that_campus(monkeypatch):
    monkeypatch.setattr(PlazaFlow, "_now", staticmethod(lambda _ctx: 0))  # the real clock drops past free slots
    social = FakeSocial([meetup("보드게임", "17:30", True), meetup("점심", "12:30", False),
                         meetup("인사캠 산책", "17:30", True, campus="인문사회")])  # fmt: skip
    q = "오늘 공강에 자과캠에서 할 거 있어?"
    f = flow(social)
    assert f.starts(q)
    r = f.handle(ctx(), q)
    assert "09:00~12:00" in r.text and "16:50~21:00" in r.text
    assert "보드게임" in r.text and "점심" not in r.text and "인사캠 산책" not in r.text
    assert "다른 사람의 시간표는" in r.text


def test_no_timetable_is_said_not_guessed():
    r = flow(FakeSocial([meetup("보드게임", "17:30", False)]), courses=[]).handle(ctx(), "오늘 공강에 할 거 있어?")
    assert "시간표가 없어서" in r.text and "보드게임" not in r.text


def test_abbreviation_matches_one_class():
    assert [c["code"] for c in match_course("소공개 시험 스터디 열고 싶어", COURSES)] == ["SWE3002"]
    assert match_course("자료구조 스터디", COURSES) == []


def test_study_is_a_draft_until_confirmed_then_published_once():
    social, state = FakeSocial(), {}
    f = flow(social)
    r = f.handle(ctx(state), "소공개 시험 스터디 열고 싶어")
    assert r.status == "ask" and "아직 올리지 않았어요" in r.text and social.created == []
    assert "소프트웨어공학개론 시험 스터디" in r.text and state["draft"]["courseCode"] == "SWE3002"
    assert state["draft"]["time"] in ("09:00", "17:00", "17:30")  # a free gap of mine, never during class
    r = f.handle(ctx(state, active=True), "6명으로 해줘")
    assert "인원: 6명" in r.text and social.created == []
    r = f.handle(ctx(state, active=True), "오후 5시로")
    assert "17:00" in r.text
    r = f.handle(ctx(state, active=True), "올려줘")
    assert r.status == "answered" and len(social.created) == 1 and social.created[0]["capacity"] == 6
    assert "draft" not in state
    assert f.handle(ctx(state, active=True), "올려줘") is None  # nothing pending -> not published twice


def test_cancel_drops_the_draft():
    social, state = FakeSocial(), {}
    f = flow(social)
    f.handle(ctx(state), "소공개 시험 스터디 열고 싶어")
    r = f.handle(ctx(state, active=True), "취소할래")
    assert "아무것도 올리지 않았어요" in r.text and social.created == [] and "draft" not in state


def test_same_class_groups_are_linked_in_the_draft():
    social = FakeSocial([meetup("소공개 기말 스터디", "18:00", True, courseCode="SWE3002")])
    r = flow(social).handle(ctx({}), "소공개 시험 스터디 열고 싶어")
    assert "같은 수업 스터디가 이미 1개" in r.text and "소공개 기말 스터디" in r.text
