"""Regression snapshot on a realistic notice board: 15 notices, 18 questions (status, sources, deadline).

Regenerate after an intended change: CP_UPDATE_SNAPSHOT=1 pytest tests/agent/test_real_notice_snapshot.py
"""

import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.crawl import store  # noqa: E402

from app.agent.agents.guide import GuideAgent  # noqa: E402
from app.contracts.chat import DoneEvent  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

SNAPSHOT = Path(__file__).parent / "snapshots" / "real_notice_board.json"
TODAY = date(2026, 12, 6)
ROWS = [
    (
        "2027학년도 1학기 수강신청 일정 안내",
        "2026-12-01",
        "2027학년도 1학기 수강신청은 2027년 2월 10일부터 2월 13일까지 GLS에서 진행합니다. 학년별 일정을 확인하세요.",
        "2027-02-13",
    ),
    (
        "2027학년도 1학기 수강신청 변경(정정) 기간 안내",
        "2026-12-02",
        "수강신청 변경 기간은 2027년 3월 2일부터 3월 8일까지입니다.",
        "2027-03-08",
    ),
    (
        "2027학년도 1학기 국가장학금 1차 신청 안내",
        "2026-11-20",
        "한국장학재단 누리집에서 신청. 신청 기간 2026년 11월 20일 ~ 12월 18일",
        "2026-12-18",
    ),
    (
        "[변경] 2027학년도 1학기 국가장학금 1차 신청 기간 연장 안내",
        "2026-12-03",
        "국가장학금 1차 신청 기간이 12월 24일까지로 연장되었습니다.",
        "2026-12-24",
    ),
    ("2026학년도 2학기 교내 성적장학금 선발 결과 안내", "2026-09-05", "성적장학금 선발 결과를 공지합니다.", None),
    (
        "2027학년도 1학기 기숙사(생활관) 신입생 입사 신청 안내",
        "2026-12-04",
        "신입생 생활관 입사 신청 기간은 2027년 1월 5일부터 1월 12일까지입니다.",
        "2027-01-12",
    ),
    (
        "2027학년도 1학기 휴학 및 복학 신청 안내",
        "2026-12-05",
        "휴학·복학 신청은 2027년 1월 2일부터 2월 20일까지 GLS에서 신청합니다.",
        "2027-02-20",
    ),
    (
        "2026학년도 동계 계절학기 수강신청 안내",
        "2026-11-15",
        "동계 계절학기 수강신청은 11월 24일부터 11월 27일까지입니다.",
        "2026-11-27",
    ),
    (
        "2027학년도 1학기 등록금 납부 안내",
        "2026-12-05",
        "등록금 납부 기간은 2027년 2월 20일부터 2월 25일까지입니다.",
        "2027-02-25",
    ),
    ("2027-1 교환학생 파견 지원자 모집", "2026-10-01", "교환학생 지원 마감 2026년 10월 20일", "2026-10-20"),
    ("2026학년도 후기 학위수여식(졸업식) 안내", "2026-07-10", "후기 학위수여식은 8월 21일에 열립니다.", None),
    ("소프트웨어대학 학부연구생 모집", "2026-12-02", "학부연구생 지원 마감 12월 13일", "2026-12-13"),
    ("겨울방학 글로벌 버디 프로그램 참가자 모집", "2026-12-01", "버디 프로그램 신청은 12월 18일까지", "2026-12-18"),
    (
        "도서관 겨울방학 운영 시간 안내",
        "2026-12-04",
        "겨울방학 중 중앙도서관은 평일 9시부터 18시까지 운영합니다.",
        None,
    ),
    (
        "2027학년도 1학기 복수전공 신청 안내",
        "2026-11-28",
        "복수전공 신청 기간은 12월 9일부터 12월 15일까지입니다.",
        "2026-12-15",
    ),
]
QUESTIONS = (
    "수강신청 언제야?", "수강 정정 기간", "국가장학금 마감 언제야?", "국가장학금 신청 방법", "성적장학금", "기숙사 신청",
    "휴학 신청 방법", "복학 언제까지 신청해?", "계절학기 수강신청", "등록금 납부 기간", "교환학생 지원", "졸업식 언제야?",
    "학부연구생", "도서관 운영 시간", "복수전공 신청 기간", "전과 신청", "장학금 종류 알려줘", "버디 프로그램 마감",
)  # fmt: skip


@pytest.fixture
def board(tmp_path):
    db = store.open_db(tmp_path / "notices.db")
    for i, (title, posted, body, deadline) in enumerate(ROWS, 1):
        row = {"source_id": "src_skku_demo", "url": f"https://notice.example.test/{i}", "title": title}
        row |= {"posted_at": posted, "body": body, "deadline": deadline, "deadline_certain": 1 if deadline else 0}
        store.upsert(db, row, "n")
    db.close()
    return NoticeStore(tmp_path / "notices.db")


def outcome(agent, question):
    async def go():
        return [e async for e in agent.ask("u", f"rn-{question}", question)]

    done = asyncio.run(go())[-1]
    assert isinstance(done, DoneEvent)
    return {"status": done.status, "sources": [s.url for s in done.sources], "deadline": done.deadline}


def test_real_notice_board_keeps_its_outcome(board):
    agent = GuideAgent(notice_store=board, today=TODAY)
    actual = {q: outcome(agent, q) for q in QUESTIONS}
    if os.environ.get("CP_UPDATE_SNAPSHOT") == "1":
        SNAPSHOT.write_text(json.dumps(actual, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        pytest.skip("snapshot updated")
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    changed = {q: (expected.get(q), actual[q]) for q in QUESTIONS if expected.get(q) != actual[q]}
    assert not changed, json.dumps(changed, ensure_ascii=False, indent=1)
