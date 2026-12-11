"""P1 agent retrieval over real notices (synthetic fixture notices.db; no network, no private_data)."""

import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.crawl import store  # noqa: E402

from app.agent.agents.guide import GuideAgent  # noqa: E402
from app.agent.core.trace import TRACE_BUFFER  # noqa: E402
from app.agent.tools.notices import NoticeSearchTool  # noqa: E402
from app.contracts.chat import DeltaEvent, DoneEvent  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 2)

# (title, posted_at, body, deadline, certain)
FIXTURE = [
    (
        "2026학년도 2학기 국가장학금 2차 신청 안내",
        "2026-11-20",
        "신청기간 12/1~12/16 한국장학재단 홈페이지",
        "2026-12-16",
        1,
    ),
    ("2025학년도 교내 장학금 안내", "2025-03-01", "교내 장학금 신청 방법 안내", None, 0),
    ("2027학년도 1학기 수강신청 일정 안내", "2026-11-28", "수강신청 기간과 유의사항을 안내합니다", None, 0),
    ("2026학년도 1학기 수강신청 정정 안내", "2026-02-20", "수강신청 정정 기간 안내", None, 0),
    ("수강신청 유의사항 안내", "2026-09-01", "수강신청 시 유의사항", None, 0),
    ("2027학년도 1학기 학사일정 안내", "2026-11-30", "개강 3월 2일, 학사일정 전체 안내", None, 0),
    ("2026학년도 2학기 복학 신청 안내", "2026-11-10", "복학 신청 방법 안내", "2026-12-05", 1),
    # Weekday does not match 2026-12-20 (a Sunday): the extractor keeps the date but marks it uncertain.
    ("겨울방학 기숙사 입사 신청 안내", "2026-11-25", "기숙사 입사 신청 (12/20(월)까지)", "2026-12-20", 0),
    ("겨울 계절학기 학점교류 수강 안내", "2026-11-26", "계절학기 학점교류", None, 0),
    ("창업보육센터 신규 입주기업 모집", "2026-12-01", "창업보육센터 입주", "2026-12-17", 1),
    ("문과대학 행정조교 모집", "2026-12-01", "행정조교 채용", None, 0),
    ("2027-1 교환학생 선발 안내", "2026-11-18", "교환학생 선발 일정", None, 0),
    ("2027학년도 1학기 등록금 납부 안내", "2026-11-29", "등록금 납부 기간 안내", None, 0),
    ("운동장 사용 신청 안내", "2026-12-02", "인문사회과학캠퍼스 운동장 사용", "2026-12-10", 1),
    ("동계 학부생 연구학점제 URP 신청 안내", "2026-12-02", "URP 1형 신청", "2026-12-02", 1),
]


@pytest.fixture
def notice_store(tmp_path):
    return build_store(tmp_path / "notices.db", FIXTURE)


def build_store(path, rows):
    db = store.open_db(path)
    for i, (title, posted, body, deadline, certain) in enumerate(rows, 1):
        store.upsert(
            db,
            {
                "source_id": "src_t",
                "url": f"https://www.skku.edu/notice/{i}",
                "title": title,
                "posted_at": posted,
                "body": body,
                "deadline": deadline,
                "deadline_certain": certain,
            },
            "n",
        )
    db.close()
    return NoticeStore(path)


CASES = [
    ("장학금 신청 언제까지야?", "2026학년도 2학기 국가장학금 2차 신청 안내"),
    ("장학금 알려줘", "2026학년도 2학기 국가장학금 2차 신청 안내"),
    ("수강신청 일정 알려줘", "2027학년도 1학기 수강신청 일정 안내"),
    ("학사일정 알려줘", "2027학년도 1학기 학사일정 안내"),
    ("기숙사 입사 신청은 어떻게 해?", "겨울방학 기숙사 입사 신청 안내"),
    ("계절학기 학점교류 알려줘", "겨울 계절학기 학점교류 수강 안내"),
    ("창업보육센터 입주기업 모집", "창업보육센터 신규 입주기업 모집"),
    ("행정조교 모집 공고 있어?", "문과대학 행정조교 모집"),
    ("교환학생 선발 일정", "2027-1 교환학생 선발 안내"),
    ("등록금 납부 언제야", "2027학년도 1학기 등록금 납부 안내"),
    ("운동장 사용 신청", "운동장 사용 신청 안내"),
    ("연구학점제 URP 신청", "동계 학부생 연구학점제 URP 신청 안내"),
    ("복학 신청 방법", "2026학년도 2학기 복학 신청 안내"),
    ("개강 언제야?", "2027학년도 1학기 학사일정 안내"),
]


@pytest.mark.parametrize(("question", "expected"), CASES)
def test_question_ranks_expected_notice_first(notice_store, question, expected):
    hits = NoticeSearchTool(notice_store, today=TODAY).search(question)
    assert hits, question
    assert hits[0].notice.title == expected


def test_recency_boost_prefers_fresher_among_equally_relevant(notice_store):
    titles = [h.notice.title for h in NoticeSearchTool(notice_store, today=TODAY).search("수강신청")]
    assert titles.index("2027학년도 1학기 수강신청 일정 안내") < titles.index("2026학년도 1학기 수강신청 정정 안내")


def test_agent_returns_one_hit_for_duplicate_board_rows(notice_store):
    db = store.open_db(notice_store.path)
    store.upsert(
        db,
        {
            "source_id": "src_mirror",
            "url": "https://mirror.test/1",
            "title": "2026학년도 2학기 국가장학금 2차 신청 안내",
            "posted_at": "2026-11-20",
            "body": "신청기간 12/1~12/16 한국장학재단 홈페이지",
            "deadline": "2026-12-16",
            "deadline_certain": 1,
        },
        "n",
    )
    db.close()
    hits = NoticeSearchTool(notice_store, today=TODAY).search("장학금 신청 언제까지야?", limit=10)
    assert [hit.notice.title for hit in hits].count("2026학년도 2학기 국가장학금 2차 신청 안내") == 1


def test_unrelated_or_empty_question_returns_nothing(notice_store):
    tool = NoticeSearchTool(notice_store, today=TODAY)
    assert tool.search("학생식당 오늘 메뉴") == []
    assert tool.search("") == []
    assert tool.search("알려줘 언제") == []


def test_absent_store_returns_nothing(tmp_path):
    assert NoticeSearchTool(NoticeStore(tmp_path / "none.db"), today=TODAY).search("장학금") == []


def collect(agent, question):
    async def run():
        return [e async for e in agent.ask("u1", "s1", question)]

    return asyncio.run(run())


def agent_for(notice_store, **kw):
    return GuideAgent(notice_store=notice_store, today=TODAY, **kw)


def text_of(events):
    return "".join(e.text for e in events if isinstance(e, DeltaEvent))


def test_answer_cites_original_url_posted_date_and_notice_deadline(notice_store):
    events = collect(agent_for(notice_store), "장학금 신청 언제까지야?")
    done = events[-1]
    assert isinstance(done, DoneEvent) and done.status == "answered"
    assert done.sources[0].url == "https://www.skku.edu/notice/1"
    assert done.sources[0].postedAt == "2026-11-20"
    assert done.deadline == "2026-12-16"
    assert done.deadlineNoticeId == 7_000_001
    text = text_of(events)
    assert "2026-11-20" in text and "2026-12-16" in text
    assert "국가장학금" in text


def test_deadline_none_is_stated_honestly_and_not_invented(notice_store):
    events = collect(agent_for(notice_store), "수강신청 일정 알려줘")
    done = events[-1]
    assert done.status == "answered" and done.deadline is None and done.deadlineNoticeId is None
    assert "마감일을 확인하지 못했" in text_of(events)
    assert done.sources[0].url == "https://www.skku.edu/notice/3"


def test_uncertain_deadline_is_labelled_not_certain(notice_store):
    events = collect(agent_for(notice_store), "기숙사 입사 신청은 어떻게 해?")
    assert "확정 아님" in text_of(events)
    assert events[-1].deadline == "2026-12-20"


def test_stale_freshest_source_is_flagged(tmp_path):
    old_only = build_store(tmp_path / "old.db", [FIXTURE[1]])
    events = collect(agent_for(old_only, stale_days=30), "장학금 방법")
    done = events[-1]
    assert done.status == "answered" and done.sources[0].postedAt == "2025-03-01"
    assert "오래된" in text_of(events)


def test_fresh_source_has_no_stale_note(notice_store):
    assert "오래된" not in text_of(collect(agent_for(notice_store), "장학금 알려줘"))


def test_no_real_match_falls_back_to_labelled_synthetic_corpus(notice_store):
    # 기숙사 exists in corpus; remove it from real notices by asking something only corpus knows
    events = collect(agent_for(notice_store), "졸업 요건 안내")
    done = events[-1]
    assert done.status in {"answered", "held"}
    if done.status == "answered":
        assert "합성" in text_of(events)


def test_absent_store_labels_corpus_answer_synthetic(tmp_path):
    agent = GuideAgent(notice_store=NoticeStore(tmp_path / "none.db"), today=TODAY)
    events = collect(agent, "장학금 신청은?")
    assert events[-1].status == "answered"
    assert "합성" in text_of(events) or "데모" in text_of(events)


def test_nothing_anywhere_holds_with_department(tmp_path):
    agent = GuideAgent(notice_store=NoticeStore(tmp_path / "none.db"), today=TODAY)
    done = collect(agent, "학생식당 오늘 메뉴 알려줘")[-1]
    assert done.status == "held" and done.department is not None


def test_trace_records_tool_and_real_source_label(notice_store):
    TRACE_BUFFER.enabled = True
    try:
        collect(agent_for(notice_store), "장학금 알려줘")
        events = TRACE_BUFFER.snapshot()[-1]["events"]
    finally:
        TRACE_BUFFER.enabled = False
    assert any(e["name"] == "tool" and e["tool"] == "notice_search" for e in events)
    assert any(e["name"] == "source" and e["source_id"] == "real:src_t" for e in events)


def test_email_in_notice_is_masked_in_answer(tmp_path):
    db = store.open_db(tmp_path / "n.db")
    store.upsert(
        db,
        {
            "source_id": "src_t",
            "url": "https://www.skku.edu/notice/9",
            "title": "장학금 문의 안내",
            "posted_at": "2026-12-01",
            "body": "문의 help@school.test",
            "deadline": None,
            "deadline_certain": 0,
        },
        "n",
    )
    db.close()
    events = collect(agent_for(NoticeStore(tmp_path / "n.db")), "장학금 알려줘")
    assert "help@school.test" not in text_of(events)


REAL_DB = Path(__file__).resolve().parents[3] / "private_data" / "notices.db"


@pytest.mark.skipif(not REAL_DB.is_file(), reason="real notices.db not present")
def test_real_data_smoke_counts_and_titles_only():
    real = NoticeStore(REAL_DB)
    total = sum(real.counts_by_source().values())
    print(f"real notices: {total}")
    assert total > 0
    for q in ("장학", "수강신청", "학사일정"):
        hits = NoticeSearchTool(real).search(q)
        print(q, [(h.notice.title[:30], h.notice.posted_at) for h in hits])
        assert all(h.notice.url.startswith("https://") and h.notice.posted_at for h in hits)
