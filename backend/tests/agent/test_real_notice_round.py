"""Real-notice path: topic words decide relevance, narrower notices rank lower, the deadline comes from the right notice."""

import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.crawl import store  # noqa: E402

from app.agent.agents.guide import GuideAgent  # noqa: E402
from app.agent.agents.orchestrator import plan  # noqa: E402
from app.contracts.chat import DeltaEvent, DoneEvent  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

ROWS = [
    (
        "2027학년도 1학기 수강신청 일정 안내",
        "2026-12-01",
        "수강신청은 2027년 2월 10일부터 2월 13일까지 GLS에서 진행합니다.",
        "2027-02-13",
    ),
    (
        "2027학년도 1학기 수강신청 변경(정정) 기간 안내",
        "2026-12-02",
        "수강신청 변경 기간은 3월 2일부터 3월 8일까지입니다.",
        "2027-03-08",
    ),
    ("2027학년도 1학기 국가장학금 1차 신청 안내", "2026-11-20", "신청 기간 11월 20일 ~ 12월 18일", "2026-12-18"),
    (
        "[변경] 2027학년도 1학기 국가장학금 1차 신청 기간 연장 안내",
        "2026-12-03",
        "12월 24일까지로 연장되었습니다.",
        "2026-12-24",
    ),
    (
        "2027학년도 1학기 휴학 및 복학 신청 안내",
        "2026-12-05",
        "휴학·복학 신청은 1월 2일부터 2월 20일까지 GLS에서 신청합니다.",
        "2027-02-20",
    ),
]


@pytest.fixture
def notices(tmp_path, monkeypatch):
    path = tmp_path / "notices.db"
    db = store.open_db(path)
    for i, (title, posted, body, deadline) in enumerate(ROWS, 1):
        store.upsert(
            db,
            {
                "source_id": "src_t",
                "url": f"https://example.test/{i}",
                "title": title,
                "posted_at": posted,
                "body": body,
                "deadline": deadline,
                "deadline_certain": 1,
            },
            "n",
        )
    db.close()
    return NoticeStore(path)


def ask(notices, question):
    agent = GuideAgent(notice_store=notices, today=date(2026, 12, 6))

    async def go():
        return [e async for e in agent.ask("u", f"real:{question}", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


def test_general_notice_outranks_the_narrower_one_and_decides_the_deadline(notices):
    _, done = ask(notices, "수강신청 언제야?")
    assert done.sources[0].title.startswith("2027학년도 1학기 수강신청 일정")
    assert done.deadline == "2027-02-13"


def test_the_narrower_notice_answers_when_asked_for(notices):
    _, done = ask(notices, "수강 정정 기간")
    assert done.sources[0].title.startswith("2027학년도 1학기 수강신청 변경(정정)")
    assert done.deadline == "2027-03-08"


@pytest.mark.parametrize("question", ["휴학 신청 방법", "복학 언제까지 신청해?"])
def test_generic_words_do_not_block_a_matching_notice(notices, question):
    _, done = ask(notices, question)
    assert done.status == "answered" and done.deadline == "2027-02-20"


@pytest.mark.parametrize("question", ["전과 신청", "신청 기간"])
def test_no_topic_or_unknown_topic_is_held(notices, question):
    _, done = ask(notices, question)
    assert done.status == "held"


def test_topic_deadline_question_reads_notices_before_the_briefing(notices):
    assert [s.agent for s in plan("briefing", "국가장학금 마감 언제야?")] == [
        "notices",
        "curation",
        "activity_deadline",
        "knowledge",
    ]
    assert [s.agent for s in plan("briefing", "이번 주 마감 뭐 있어?")] == ["curation", "knowledge"]
    text, done = ask(notices, "국가장학금 마감 언제야?")
    assert done.deadline == "2026-12-24"  # the change notice, not today's briefing card
    assert "달라졌어요" in text
