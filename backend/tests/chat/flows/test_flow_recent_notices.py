"""Notices by posted date ("오늘 올라온 공지 있어?") on a synthetic notices DB, demo clock 2026-12-11."""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from tools.crawl import store as crawl_store  # noqa: E402

from app.features.chat.flows.recent_notices import RecentNoticesFlow  # noqa: E402
from app.features.chat.flows.router import FlowRouter  # noqa: E402
from app.features.chat.flows.scholarship import ScholarshipFlow  # noqa: E402
from app.features.notices.repo import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 11)
URL = "https://www.skku.edu/skku/campus/skk_comm/notice02.do?mode=view&articleNo={}"
ACADEMIC, SCHOLAR = "src_11a2e76c44cc0baf", "src_488ecdb233df7586"
ROWS = [
    (ACADEMIC, "오늘 학사 안내", "2026-12-11", "신청기간: 2026. 12. 14.(월) ~ 12. 18.(금)까지", 1),
    (SCHOLAR, "오늘 장학생 모집", "2026-12-11", "본문", 2),
    (ACADEMIC, "닷새 전 안내", "2026-12-06", "본문", 3),
    (ACADEMIC, "오래된 안내", "2026-12-04", "본문", 4),
    (SCHOLAR, "오늘 학사 안내", "2026-12-11", "같은 글의 다른 게시판 사본", 5),
]


@pytest.fixture
def router(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(tmp_path / "none.json"))
    monkeypatch.setattr("app.features.chat.flows.router._today", lambda: TODAY)
    db = crawl_store.open_db(tmp_path / "n.db")
    for source, title, posted, body, article in ROWS:
        crawl_store.upsert(
            db,
            {"source_id": source, "url": URL.format(article), "title": title, "posted_at": posted,
             "body": body, "deadline": None, "deadline_certain": 0},
            "n",
        )  # fmt: skip
    db.close()
    store = NoticeStore(tmp_path / "n.db")
    return FlowRouter([RecentNoticesFlow(store), ScholarshipFlow(store, profile=lambda _u: {})])


def ask(router, text):
    return router.handle("u", "s", text)


def test_today_lists_only_todays_notices_once_each(router):
    name, reply = ask(router, "오늘 올라온 공지 있어?")
    assert name == "recent_notices" and "**2건**" in reply.text
    assert reply.text.count("오늘 학사 안내") == 1 and "닷새 전" not in reply.text
    assert len(reply.sources) == 2 and URL.format(2) in reply.text


def test_one_week_is_seven_days_and_follow_ups_narrow_and_open(router):
    reply = ask(router, "일주일동안 올라온 공지 알려줘.")[1]
    assert "**3건**" in reply.text and "닷새 전" in reply.text and "오래된" not in reply.text
    name, scholar = ask(router, "장학 공지만 보여줘")
    assert name == "recent_notices" and "**2건**" in scholar.text  # the board copy belongs to 장학 too
    assert "**장학**" in scholar.text and "닷새 전" not in scholar.text
    ask(router, "일주일동안 올라온 학사 공지 알려줘")
    name, detail = ask(router, "1번 자세히 알려줘")
    assert name == "recent_notices" and "**오늘 학사 안내**" in detail.text and "2026-12-18" in detail.text


def test_dated_scholarship_notice_question_wins_over_open_scholarship_list(router):
    ask(router, "장학금 알려줘")
    assert ask(router, "오늘 올라온 장학 공지 있어?")[0] == "recent_notices"


def test_nothing_in_window_says_so(router, monkeypatch):
    monkeypatch.setattr("app.features.chat.flows.router._today", lambda: date(2026, 12, 20))
    reply = ask(router, "오늘 올라온 공지 있어?")[1]
    assert "없어요" in reply.text and "2026-12-11" in reply.text and reply.sources == []


def test_deadline_question_is_not_a_posted_date_question(router):
    assert not RecentNoticesFlow().starts("이번 주 마감 공지 알려줘")
