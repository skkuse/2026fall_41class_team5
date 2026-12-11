"""Flow C (scholarships) on a synthetic notices DB; LLM off, demo clock 2026-12-11, profile injected."""

import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from tools.crawl import store as crawl_store  # noqa: E402

from app.features.chat.flows.base import FlowContext  # noqa: E402
from app.features.chat.flows.router import FlowRouter  # noqa: E402
from app.features.chat.flows.scholarship import ScholarshipFlow, parse_facts  # noqa: E402
from app.features.notices.repo import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 11)
URL = "https://www.skku.edu/skku/campus/skk_comm/notice06.do?mode=view&articleNo={}"

A = """1. 장학금액 : 학기당 400만원 ※ 수혜 학기 휴학시 장학금 지급 중단
2. 지원자격
  가. 이공계열 재학중인 학부 학생
  나. 평균성적 4.0 이상
    * 2027학년도 해외교환학생, 휴학 예정자 지원 불가
3. 신청방법: 2026년 12월 02일(화) 09:00 ~ 12월 14일(월) 09:00,
   GLS-[장학영역]-[장학금보기]에서 신청
"""
B = """■ 모집 내용
  - 생활비성 장학금
■ 진행 일정
  - 서류 접수 : 2026.12.09 (수) ~ 2026.12.12 (토)
  - 합격자 발표 : 2026.12.24 (목)
"""
C = """1. 지원대상 : 한국 내 학교에서 공부하는 한국 학생 및 외국인 학생
  (1) 대학생, 대학원생(석사)
  (2) 저소득층 자녀
2. 제출서류
  (1) 추천서 1부
3. 신청기간 : 2026년 12월 28일(월) ~ 2027년 1월 4일(월) 오후 3시까지
"""
GRAD = """1. 지원자격: 석사 또는 박사과정 재학생
2. 접수기간: 2026. 12. 1.(화) ~ 12. 20.(일)까지
"""
ROWS = [
    ("2027년도 운해장학재단 장학생 선발 안내(~12.14(월) 09:00까지)", "2026-12-07", A, 1),
    ("2026년 하반기 사랑나눔장학생 모집 안내", "2026-12-04", B, 2),
    ("2027학년도 드림재단 장학생 선발공고", "2026-12-07", C, 3),
    ("2027년 대학원 연구 장학생 모집", "2026-12-05", GRAD, 4),
    ("[재공지] (마감) 2026학년도 수원지역동문회 장학생 선발 안내(~12/3)", "2026-12-03", "신청: ~12/3", 5),
    ("2026학년도 겨울 계절수업 안내", "2026-12-01", "교환학생 계절수업 안내", 6),
]


def build(path, rows):
    db = crawl_store.open_db(path)
    for title, posted, body, article in rows:
        crawl_store.upsert(
            db,
            {"source_id": "skku_notice", "url": URL.format(article), "title": title, "posted_at": posted,
             "body": body, "deadline": None, "deadline_certain": 0},
            "n",
        )  # fmt: skip
    db.close()
    return NoticeStore(path)


@pytest.fixture
def flow(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", TODAY.isoformat())
    verified = tmp_path / "verified.json"
    verified.write_text(json.dumps({"notices": {URL.format(1): {"ok": True}}}), encoding="utf-8")
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(verified))
    monkeypatch.setattr("app.features.chat.flows.router._today", lambda: TODAY)
    return ScholarshipFlow(build(tmp_path / "n.db", ROWS), profile=lambda _uid: {})


def ctx(state, active=False):
    return FlowContext("u", "s", TODAY, active, state, {})


def test_candidates_labels_and_closed_excluded(flow):
    state = {}
    reply = flow.handle(ctx(state), "나한테 맞는 장학금 있어?")
    assert reply.status == "ask"  # no 학적/plan known: show candidates and ask
    assert "수원지역동문회" not in reply.text and "마감된 1건 제외" in reply.text
    assert "| 장학 공고 | 마감 | 확인된 조건 | 추가 확인 필요 | 신청 |" in reply.text
    assert "2026-12-14(월) · D-3 · 원문 확인됨" in reply.text
    assert "2026-12-12(토) · D-1 · 원문 미확인" in reply.text
    assert "자격 확인 필요" in reply.text and "학적 정보 필요" in reply.text
    assert "성적 기준" in reply.text and "추천서" in reply.text
    assert "계절수업" not in reply.text
    assert reply.deadline is None
    assert len(state["shown"]) == 4  # grad-only stays until 학부 is known
    assert reply.sources[0][1].startswith("https://www.skku.edu/")


def test_exchange_plan_statement_and_flags(flow):
    r = FlowRouter([flow])
    r.handle("u", "s", "받을 수 있는 장학금 알려줘")
    name, reply = r.handle("u", "s", "학부 재학생이고 다음 학기에 교환학생 갈 예정이야.")
    assert name == "scholarship" and reply.status == "answered"
    assert "교환학생 대상 장학 공고는 확인되지 않았어요" in reply.text
    assert "학부 재학생 포함" in reply.text
    table = reply.text.split("표에서 뺀")[0]
    assert "운해장학재단" not in table  # "해외교환학생 ... 예정자 지원 불가"
    assert "해외교환학생, 휴학 예정자 지원 불가" in reply.text
    assert "대학원 연구 장학생" not in table  # graduate-only, user is 학부
    assert "자격 확인 필요" in table


def test_earliest_among_shown_only_with_dday(flow):
    r = FlowRouter([flow])
    r.handle("u", "s", "나한테 맞는 장학금 있어?")
    r.handle("u", "s", "학부 재학생이고 다음 학기에 교환학생 갈 예정이야.")
    name, reply = r.handle("u", "s", "그중 제일 빨리 마감하는 건 뭐야?")
    assert name == "scholarship"
    assert "사랑나눔장학생" in reply.text and "D-1" in reply.text
    assert reply.deadline == "2026-12-12"
    assert reply.sources == [("2026년 하반기 사랑나눔장학생 모집 안내", URL.format(2))]
    name, again = r.handle("u", "s", "그럼 언제까지야?")
    assert name == "scholarship" and again.deadline == "2026-12-12"


def test_earliest_respects_shown_list(flow):
    state = {"shown": [3]}  # only the 드림재단 row was shown
    reply = flow.handle(ctx(state, active=True), "그중 제일 빨리 마감하는 건 뭐야?")
    assert "드림재단" in reply.text and reply.deadline == "2027-01-04" and "D-24" in reply.text


def test_when_without_focus_asks_which(flow):
    reply = flow.handle(ctx({"shown": [1, 2]}, active=True), "그럼 언제까지야?")
    assert reply.status == "ask" and "운해장학재단" in reply.text and "사랑나눔" in reply.text


def test_active_scholarship_leaves_other_topics(flow):
    state = {}
    flow.handle(ctx(state), "나한테 맞는 장학금 있어?")
    before = json.dumps(state, sort_keys=True)
    for text in (
        "동아리 추천해줘",
        "오늘 뭐 해야 해?",
        "졸업까지 몇 학점 남았어?",
        "학과진입은 어떻게 해?",
        "시간표 짜줘",
    ):
        assert flow.handle(ctx(state, active=True), text) is None
    assert json.dumps(state, sort_keys=True) == before


def test_strict_starts(flow):
    assert flow.starts("나한테 맞는 장학금 있어?") and flow.starts("받을 수 있는 장학금 알려줘")
    for text in ("시간표 짜줘", "오늘 뭐 해야 해?", "동아리 추천해줘", "그중 제일 빨리 마감하는 건 뭐야?"):
        assert not flow.starts(text)


def test_new_conversation_is_not_a_follow_up(flow):
    r = FlowRouter([flow])
    r.handle("u", "s", "나한테 맞는 장학금 있어?")
    assert r.handle("u", "s2", "그중 제일 빨리 마감하는 건 뭐야?") is None


def test_empty_data_is_held(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", TODAY.isoformat())
    flow = ScholarshipFlow(NoticeStore(tmp_path / "missing.db"), profile=lambda _uid: {})
    assert flow.handle(ctx({}), "나한테 맞는 장학금 있어?") is None  # no DB: the general agent answers
    only_closed = ScholarshipFlow(build(tmp_path / "c.db", ROWS[4:5]), profile=lambda _uid: {})
    reply = only_closed.handle(ctx({}), "장학금 있어?")
    assert reply.status == "held" and "마감 1건 제외" in reply.text


def test_profile_department_means_undergrad(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", TODAY.isoformat())
    flow = ScholarshipFlow(build(tmp_path / "n.db", ROWS), profile=lambda _uid: {"department": "소프트웨어학과"})
    reply = flow.handle(ctx({}), "장학금 있어?")
    assert "대학원 연구 장학생" in reply.text.split("표에서 뺀")[1]
    assert "학부 재학생 포함" in reply.text


def test_parse_facts_rules():
    assert parse_facts("학부 재학생이고 다음 학기에 교환학생 갈 예정이야.") == {
        "level": "undergrad", "plan": "exchange", "enroll": "enrolled"}  # fmt: skip
    assert parse_facts("대학원생인데 휴학 중이야") == {"level": "grad", "enroll": "leave"}
    assert parse_facts("다음 학기 휴학할 예정") == {"plan": "leave"}


def test_named_scholarship_not_collected_is_not_answered_with_another(flow):
    reply = FlowRouter([flow]).handle("u", "s", "국가장학금 마감 언제야?")[1]
    assert reply.status == "held" and "국가장학" in reply.text and "찾지 못했어요" in reply.text
    assert reply.sources == [] and reply.deadline is None and "사랑나눔" not in reply.text


@pytest.mark.parametrize("question", ["운해장학재단 마감 언제야?", "운해 장학금 언제까지야?"])
def test_named_scholarship_answers_that_notice(flow, question):
    reply = FlowRouter([flow]).handle("u", "s", question)[1]
    assert "2026-12-14(월)" in reply.text and reply.sources[0][1] == URL.format(1)
    assert len(reply.sources) == 1


def test_open_list_question_is_still_a_list(flow):
    reply = FlowRouter([flow]).handle("u", "s", "현재 신청 기간인 장학금 종류 알려줘.")[1]
    assert "마감 전인 장학 공고" in reply.text
