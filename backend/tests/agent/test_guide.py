import asyncio

import pytest

from app.agent import ask
from app.contracts.chat import DeltaEvent, DoneEvent, ResetEvent


@pytest.fixture(autouse=True)
def _no_real_notices(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))


def collect(question):
    async def run():
        return [event async for event in ask("demo-user", "s1", question)]

    return asyncio.run(run())


def test_beta_greeting_is_friendly_and_rule_based(monkeypatch):
    monkeypatch.setenv("CP_BETA", "1")
    events = collect("안녕하세요")
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].status == "answered"
    text = " ".join(e.text for e in events if isinstance(e, DeltaEvent))
    assert "반가워요" in text
    assert "LLM" not in text
    assert not events[-1].sources


def test_non_beta_greeting_is_answered_too(monkeypatch):
    """PAGE-REVIEW A4: the official screens greet back instead of holding (12/08 change)."""
    monkeypatch.delenv("CP_BETA", raising=False)
    events = collect("안녕하세요")
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].status == "answered"


def test_beta_synthetic_notice_is_explicitly_labelled(monkeypatch):
    monkeypatch.setenv("CP_BETA", "1")
    events = collect("수강신청 일정이 궁금해")
    assert isinstance(events[-1], DoneEvent)
    text = " ".join(e.text for e in events if isinstance(e, DeltaEvent))
    assert events[-1].status == "answered"
    assert "데모(합성)" in text


def test_f2_happy_path_searches_and_answers_offline():
    events = collect("수강신청 일정이 궁금해")
    assert any(isinstance(e, DeltaEvent) for e in events)
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].status == "answered"


def test_f2_out_of_scope_is_explicit():
    events = collect("오늘 날씨 알려줘")
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].status == "out_of_scope"


def test_f2_invalid_first_draft_resets_and_retries():
    events = collect("리셋 수강신청")
    assert any(isinstance(e, ResetEvent) for e in events)
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].status == "answered"


def test_scholarship_short_question_answers_with_notice_deadline_and_posted_source():
    done = collect("장학금 신청은?")[-1]
    assert isinstance(done, DoneEvent)
    assert done.status == "answered"
    assert done.sources and done.sources[0].postedAt
    from app import services

    cards = services.get("briefing").today("demo-user").briefings
    assert done.deadline == next(str(c.deadline) for c in cards if c.briefingId == 5501)
    assert done.deadlineNoticeId == 5501


def test_scholarship_how_to_question_answers_with_notice_deadline():
    done = collect("장학금 신청은 어떻게 해?")[-1]
    assert isinstance(done, DoneEvent)
    assert done.status == "answered" and done.sources and done.deadline


def test_registration_schedule_answers_with_source():
    done = collect("수강신청 일정 알려줘")[-1]
    assert isinstance(done, DoneEvent)
    assert done.status == "answered" and done.sources


def test_dormitory_admission_deadline_answers_with_source():
    done = collect("기숙사 입사 신청은 언제까지야?")[-1]
    assert isinstance(done, DoneEvent)
    assert done.status == "answered" and done.sources


def test_truly_unsupported_question_is_held_with_department():
    done = collect("학생식당 오늘 메뉴 알려줘")[-1]
    assert isinstance(done, DoneEvent)
    assert done.status == "held" and done.department is not None


def test_smalltalk_matches_only_whole_greetings():
    from app.agent.agents.guide import _is_beta_smalltalk

    for text in ("안녕하세요!", "감사합니다", "뭐 할 수 있어?", "Thanks"):
        assert _is_beta_smalltalk(text), text
    for text in ("일반 가이드 알려줘", "감사합니다, 장학금 마감은 언제야?", "안녕 수강신청 일정 알려줘"):
        assert not _is_beta_smalltalk(text), text
