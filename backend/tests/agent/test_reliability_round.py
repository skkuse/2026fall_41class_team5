"""P1 reliability round: FR-F2-05 change statement, FR-AGT-10/NFR-REL-04 trace detail,
NFR-SEC-07 recorded tool rejection, NFR-AVL-02 LLM outage, FR-F2-01 question length."""

import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.crawl import store  # noqa: E402

from app.agent.agents import guide  # noqa: E402
from app.agent.agents.guide import GuideAgent  # noqa: E402
from app.agent.core.llm import FallbackLLM, OfflineLLM  # noqa: E402
from app.agent.core.tools import ToolRegistry  # noqa: E402
from app.agent.core.trace import TRACE_BUFFER  # noqa: E402
from app.contracts.chat import DeltaEvent, DoneEvent  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 2)


def build_store(path, rows):
    db = store.open_db(path)
    for i, (title, posted, body, deadline) in enumerate(rows, 1):
        store.upsert(
            db,
            {
                "source_id": "src_t",
                "url": f"https://example.test/notice/{i}",
                "title": title,
                "posted_at": posted,
                "body": body,
                "deadline": deadline,
                "deadline_certain": 1 if deadline else 0,
            },
            "n",
        )
    db.close()
    return NoticeStore(path)


def run(agent, question):
    async def go():
        return [e async for e in agent.ask("u", "s", question)]

    events = asyncio.run(go())
    assert isinstance(events[-1], DoneEvent)
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), events[-1]


@pytest.fixture
def trace_on(monkeypatch):
    monkeypatch.setattr(TRACE_BUFFER, "enabled", True)
    TRACE_BUFFER._items.clear()
    yield
    TRACE_BUFFER._items.clear()


def last_trace():
    return TRACE_BUFFER.snapshot()[-1]


def names(trace):
    return [e["name"] for e in trace["events"]]


# ---------------------------------------------------------------- FR-F2-05 change statement
def test_changed_deadline_between_same_topic_notices_is_stated(tmp_path):
    notices = build_store(
        tmp_path / "n.db",
        [
            (
                "2026학년도 2학기 국가장학금 신청 안내",
                "2026-11-10",
                "국가장학금 신청 기간 안내 (~12/10까지)",
                "2026-12-10",
            ),
            (
                "[변경] 2026학년도 2학기 국가장학금 신청 안내",
                "2026-11-25",
                "국가장학금 신청 기간 연장 (~12/16까지)",
                "2026-12-16",
            ),
        ],
    )
    text, done = run(GuideAgent(notice_store=notices, today=TODAY), "국가장학금 신청 안내")
    assert done.status == "answered"
    assert "이전 공지" in text and "2026-12-16" in text and "2026-12-10" in text
    assert done.deadline == "2026-12-16"  # the newer notice decides
    assert len(done.sources) == 2


def test_no_change_statement_when_deadlines_match_or_topics_differ(tmp_path):
    same = build_store(
        tmp_path / "same.db",
        [
            ("국가장학금 신청 안내", "2026-11-10", "국가장학금 신청", "2026-12-16"),
            ("국가장학금 신청 안내 (재공지)", "2026-11-25", "국가장학금 신청", "2026-12-16"),
        ],
    )
    text, _ = run(GuideAgent(notice_store=same, today=TODAY), "국가장학금 신청 안내")
    assert "이전 공지" not in text
    other = build_store(
        tmp_path / "other.db",
        [
            ("국가장학금 신청 안내", "2026-11-10", "국가장학금 신청", "2026-12-10"),
            ("기숙사 입사 신청 안내", "2026-11-25", "국가장학금 수혜자 기숙사 신청", "2026-12-20"),
        ],
    )
    text, _ = run(GuideAgent(notice_store=other, today=TODAY), "국가장학금 신청 안내")
    assert "이전 공지" not in text


# ---------------------------------------------------------------- FR-AGT-10 / NFR-REL-04 trace detail
def test_trace_records_intent_verification_and_outcome(trace_on, tmp_path):
    run(GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db")), "수강신청 일정 알려줘")
    trace = last_trace()
    assert {"intent", "verify"} <= set(names(trace))
    verify = next(e for e in trace["events"] if e["name"] == "verify")
    assert verify["ok"] is True and verify["errors"] == []
    assert trace["status"] == "answered" and trace["elapsed_ms"] >= 0
    assert "수강신청" not in str(trace)  # still no question text


def test_trace_records_failed_verification_codes_before_retry(trace_on, tmp_path):
    run(GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db")), "리셋 수강신청")
    verifies = [e for e in last_trace()["events"] if e["name"] == "verify"]
    assert verifies[0]["ok"] is False and "unknown_citation" in verifies[0]["errors"]
    assert verifies[-1]["ok"] is True


def test_trace_records_held_and_stale_cases(trace_on, tmp_path):
    run(GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db")), "학생식당 오늘 메뉴 알려줘")
    assert last_trace()["status"] == "held"
    old = build_store(tmp_path / "old.db", [("교내 장학금 안내", "2025-03-01", "교내 장학금 신청 방법", None)])
    run(GuideAgent(notice_store=old, today=TODAY, stale_days=30), "교내 장학금 방법")
    stale = next(e for e in last_trace()["events"] if e["name"] == "stale")
    assert stale["days"] > 30


def test_tool_calls_record_their_duration(trace_on, tmp_path):
    run(GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db")), "수강신청 일정 알려줘")
    done = [e for e in last_trace()["events"] if e["name"] == "tool_done"]
    assert done and all(e["duration_ms"] >= 0 and e["tool"] for e in done)


# ---------------------------------------------------------------- NFR-SEC-07 recorded rejection
def test_rejected_tools_are_recorded():
    rejected = []
    registry = ToolRegistry(allowed_tools={"a"}, on_reject=rejected.append)
    registry.register("a", lambda: 1)
    with pytest.raises(KeyError):
        registry.register("b", lambda: 2)
    with pytest.raises(KeyError):
        registry.call("c")
    assert rejected == ["b", "c"]


# ---------------------------------------------------------------- NFR-AVL-02 LLM outage
class Down:
    async def generate(self, question, context):
        raise OSError("LLM down")


def test_chat_still_answers_when_the_llm_is_down(trace_on, tmp_path, monkeypatch):
    monkeypatch.setattr(guide, "default_llm", lambda: FallbackLLM(Down(), OfflineLLM()))
    text, done = run(GuideAgent(notice_store=NoticeStore(tmp_path / "absent.db")), "수강신청 일정 알려줘")
    assert done.status == "answered" and "2월 28일" in text
    llm = next(e for e in last_trace()["events"] if e["name"] == "llm")
    assert llm["provider"] == "offline_fallback" and llm["reason"] == "OSError"


# ---------------------------------------------------------------- FR-F2-01 question length 1-500
@pytest.mark.parametrize(("length", "status"), [(0, 400), (501, 400), (500, 200), (1, 200)])
def test_question_length_is_enforced_over_http(client, length, status):
    r = client.post(
        "/api/v1/chat/messages",
        json={"sessionId": "s", "question": "가" * length},
        headers={"X-Dev-User": "demo-user"},
    )
    assert r.status_code == status


# ---------------------------------------------------------------- an empty draft is not a failed verification
class Empty:
    calls = 0

    async def generate(self, question, context):
        Empty.calls += 1
        return []


def test_empty_draft_holds_at_once_without_a_retry(trace_on, tmp_path):
    from app.contracts.chat import ResetEvent, StatusEvent

    Empty.calls = 0
    agent = GuideAgent(llm=Empty(), notice_store=NoticeStore(tmp_path / "absent.db"))

    async def go():
        return [e async for e in agent.ask("u", "empty", "기숙사 신청 방법")]

    events = asyncio.run(go())
    assert Empty.calls == 1
    assert not any(isinstance(e, ResetEvent) for e in events)
    assert not any(isinstance(e, StatusEvent) and e.stage == "retrying" for e in events)
    assert events[-1].status == "held"
    assert "empty_draft" in names(last_trace())
