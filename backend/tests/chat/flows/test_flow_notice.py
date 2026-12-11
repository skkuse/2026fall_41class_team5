"""Flow B (notice -> deadline + how to apply) on a synthetic notices DB; LLM off, demo clock 2026-12-11."""

import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from tools.crawl import store as crawl_store  # noqa: E402

from app.features.chat.flows.base import FlowContext  # noqa: E402
from app.features.chat.flows.notice import NoticeFlow  # noqa: E402
from app.features.chat.flows.router import FlowRouter  # noqa: E402
from app.features.notices.repo import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 11)
URL = "https://www.skku.edu/skku/campus/skk_comm/notice02.do?mode=view&articleNo={}"

MAJOR_BODY = """2027학년도 1학기 학과진입 안내

Ⅰ. 대상자

 1. 신청대상: 대계열로 입학하여 1학년 2학기 이상 재학 중인 학생

Ⅱ. 신청 안내

 1. 1차 신청기간
  가. 전 계열 공통: 2026. 12. 14.(월) 10:00∼12. 18.(금) 18:00까지(‘저장시점’기준)

 2. 최종 신청(변경)기간
  가. 전 계열 공통: 2027. 1. 26.(화)~1. 27.(수)

 3. 최종 결과 발표
  가. 진입확정 발표일: 2027. 1. 29.(금) 10:00

 4. 학과진입 신청방법
  가. 신청방법
    1) 학사서비스 시스템(GLS)을 통해 직접 신청
      ☞ 신청방법: GLS ⇨ 신청/자격관리 ⇨ 전공신청 ⇨ 학과신청(대계열) ⇨ 신청
"""

ROWS = [
    # (id-order) title, posted_at, body, url article
    ("2027학년도 1학기 대계열 학과진입 안내", "2026-12-02", MAJOR_BODY, 1),
    ("겨울방학 기숙사 입사 안내", "2026-12-01", "기숙사 입사 안내입니다. 문의는 생활관으로.", 2),
    ("2026학년도 수강신청 정정 안내", "2026-11-20", "1. 정정기간: 2026. 11. 24.(화) ~ 11. 27.(금)", 3),
]


def build(path, rows):
    db = crawl_store.open_db(path)
    for title, posted, body, article in rows:
        crawl_store.upsert(
            db,
            {
                "source_id": "skku_notice",
                "url": URL.format(article),
                "title": title,
                "posted_at": posted,
                "body": body,
                "deadline": None,
                "deadline_certain": 0,
            },
            "n",
        )
    db.close()
    return NoticeStore(path)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", TODAY.isoformat())
    verified = tmp_path / "verified.json"
    verified.write_text(json.dumps({"notices": {URL.format(1): {"ok": True}}}), encoding="utf-8")
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(verified))
    monkeypatch.setattr("app.features.chat.flows.router._today", lambda: TODAY)
    return tmp_path


def ctx(state=None, active=False):
    return FlowContext("u", "s", TODAY, active, {} if state is None else state, {})


def test_turn1_extracts_target_period_method_and_pinnable_deadline(env):
    flow = NoticeFlow(build(env / "n.db", ROWS))
    reply = flow.handle(ctx(), "학과진입 신청은 어떻게 해?")
    assert reply.status == "answered"
    assert reply.deadline == "2026-12-18"
    assert "2026-12-18(금) · D-7" in reply.text
    assert "**신청 대상**: 대계열로 입학하여 1학년 2학기 이상 재학 중인 학생" in reply.text
    assert "1차 신청기간: 2026. 12. 14.(월) 10:00∼12. 18.(금) 18:00까지" in reply.text
    assert "발표일" not in reply.text
    assert "GLS ⇨ 신청/자격관리 ⇨ 전공신청" in reply.text
    assert "원문 확인됨" in reply.text and "[1]" in reply.text
    assert reply.sources == [("2027학년도 1학기 대계열 학과진입 안내", URL.format(1))]
    assert all(len(line) <= 140 for line in reply.text.splitlines() if line.startswith("- "))
    assert reply.calls["llm"] == "none"


def test_turn2_same_notice_same_deadline_without_research(env):
    r = FlowRouter([NoticeFlow(build(env / "n.db", ROWS))])
    first = r.handle("u", "s", "학과진입 언제 해?")[1]
    for follow in ("그럼 언제까지고, 어디서 신청해?", "신청 언제 끝나?", "어디서 해?"):
        name, reply = r.handle("u", "s", follow)
        assert name == "notice"
        assert reply.deadline == first.deadline == "2026-12-18"
        assert reply.text.index("2026-12-18") < reply.text.index("GLS")  # deadline first, then path
        assert reply.sources == first.sources


def test_new_conversation_is_not_a_follow_up(env):
    r = FlowRouter([NoticeFlow(build(env / "n.db", ROWS))])
    r.handle("u", "s", "학과진입 신청은 어떻게 해?")
    assert r.handle("u", "s2", "어디서 해?") is None
    assert r.handle("u2", "s", "신청 언제 끝나?") is None


def test_strict_starts():
    flow = NoticeFlow(NoticeStore("/nonexistent.db"))
    for text in ("시간표 짜줘", "오늘 뭐 해야 해?", "동아리 모집 언제야?", "장학금 신청 언제야?", "안녕"):
        assert flow.starts(text) is False


def test_starts_needs_a_title_match(env):
    flow = NoticeFlow(build(env / "n.db", ROWS))
    assert flow.starts("학과진입 언제 해?")
    assert flow.starts("기숙사 신청 언제야?")
    assert not flow.starts("교환학생 모집 언제야?")  # no such title -> the general agent answers
    assert not flow.starts("학과진입")  # no request word


def test_active_notice_leaves_other_topics(env):
    flow = NoticeFlow(build(env / "n.db", ROWS))
    state = {}
    flow.handle(ctx(state), "학과진입 신청은 어떻게 해?")
    for text in ("나한테 맞는 장학금 있어?", "교환학생 모집 언제야?", "오늘 뭐 해야 해?", "동아리 추천해줘"):
        assert flow.handle(ctx(state, active=True), text) is None
    assert state == {"notice_id": state["notice_id"]}


def test_no_deadline_notice_says_so(env):
    flow = NoticeFlow(build(env / "n.db", ROWS))
    reply = flow.handle(ctx(), "기숙사 입사 신청 언제야?")
    assert "본문에서 마감일을 확인하지 못했어요" in reply.text
    assert reply.deadline is None
    assert "원문 미확인" in reply.text


def test_closed_notice_is_marked_and_not_pinnable(env):
    flow = NoticeFlow(build(env / "n.db", ROWS))
    reply = flow.handle(ctx(), "수강신청 정정 언제야?")
    assert "이미 마감" in reply.text and reply.deadline is None


def test_missing_db_follow_up_is_held(env):
    flow = NoticeFlow(NoticeStore(env / "missing.db"))
    reply = flow.handle(ctx({"notice_id": 1}, active=True), "언제까지야?")
    assert reply.status == "held" and "공지" in reply.text
