"""Regression snapshot for the 12/11 demo: 40 Ask Campus questions x CP_BETA 0/1.

For each question the outcome (status, cited source URLs, deadline) is pinned; wording may change freely.
The clock is frozen at 2026-12-02 so the briefing-based answers do not drift by day.
Regenerate after an intended change: CP_UPDATE_SNAPSHOT=1 pytest tests/agent/test_regression_snapshot.py
"""

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.agent.agents.guide import GuideAgent
from app.contracts.chat import DoneEvent

SNAPSHOT = Path(__file__).parent / "snapshots" / "ask_campus_demo.json"
QUESTIONS = (
    "수강신청 일정 알려줘", "국가장학금 신청 방법은?", "졸업요건이 궁금해요", "기숙사 신청 방법", "이번 주에 뭐 해야 해?",
    "인공지능 수업 추천해줘", "휴학 신청은 어떻게 해?", "오늘 날씨 알려줘", "안녕", "고마워요", "장학금 마감 언제야?",
    "브리핑 보여줘", "동아리 추천해줘", "요리 동아리 추천", "대외활동 있어?", "SWE3002 시간표", "월요일 강의",
    "김교수 강의 어때?", "소프트웨어공학개론 교수", "쉬운 강의 추천", "워크로드 가벼운 수업", "셔틀버스 시간표",
    "학생식당 운영 시간표", "리셋 수강신청", "등록금 납부 기간", "교환학생 지원", "졸업하려면 학점 몇 점 필요해?",
    "도서관 운영 시간", "복수전공 신청", "계절학기 수강신청 언제야?", "국가장학금 신청 기간이 언제야?", "마감 알림",
    "오늘 뭐 해야 돼?", "할 일 알려줘", "인공지능 과목 마감", "데이터 강의 추천", "자료구조개론 교수님 누구야?",
    "수강 과목 추천", "기숙사 마감은 언제까지야?", "수강신청 마감 언제까지?",
)  # fmt: skip
FROZEN = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return FROZEN.astimezone(tz) if tz else FROZEN.replace(tzinfo=None)


@pytest.fixture
def frozen_clock(monkeypatch, tmp_path):
    from app.fakes import state
    from app.features.briefing import repo

    for module in (state, repo):
        monkeypatch.setattr(module, "datetime", _Frozen)
    monkeypatch.setenv("CP_FAKE_TODAY", FROZEN.date().isoformat())  # the team's shared clock switch
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))


def outcome(question: str) -> dict:
    async def go():
        return [e async for e in GuideAgent().ask("golden", f"g-{question}", question)]

    done = asyncio.run(go())[-1]
    assert isinstance(done, DoneEvent)
    return {"status": done.status, "sources": [s.url for s in done.sources], "deadline": done.deadline}


@pytest.mark.parametrize("beta", ["0", "1"])
def test_demo_questions_keep_their_outcome(beta, frozen_clock, monkeypatch):
    monkeypatch.setenv("CP_BETA", beta)
    actual = {q: outcome(q) for q in QUESTIONS}
    if os.environ.get("CP_UPDATE_SNAPSHOT") == "1":
        stored = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}
        stored[beta] = actual
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(stored, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        pytest.skip("snapshot updated")
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))[beta]
    changed = {q: (expected.get(q), actual[q]) for q in QUESTIONS if expected.get(q) != actual[q]}
    assert not changed, json.dumps(changed, ensure_ascii=False, indent=1)
