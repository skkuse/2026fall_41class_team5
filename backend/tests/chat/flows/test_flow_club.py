"""Flow E: club recommendation from the booklet JSON + recruitment only from confirmed, open notices.

Synthetic clubs and a synthetic notices DB only (the private booklet JSON is never read in tests).
"""

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import pytest  # noqa: E402
from tools.crawl import store  # noqa: E402

from app.features.chat.flows.base import FlowContext  # noqa: E402
from app.features.chat.flows.club import ClubFlow  # noqa: E402
from app.features.chat.flows.router import FlowRouter  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

TODAY = date(2026, 12, 8)
H, N, B = "인문사회과학캠퍼스", "자연과학캠퍼스", "양 캠퍼스"


def club(name, campus, cat, acts, summary="소개", urls=(), pages=(35,)):
    return {
        "name": name,
        "campus": campus,
        "category": [cat],
        "summary": summary,
        "activities": list(acts),
        "public_url": list(urls),
        "recruitment_status": "unknown",
        "recruitment_start": None,
        "recruitment_end": None,
        "source_page": list(pages),
        "source_edition": "2026",
    }


CLUBS = [
    club("테니스회", H, "스포츠분과", ["테니스 연습"], pages=(34,)),
    club("농구사랑", H, "스포츠분과", ["농구 연습 및 경기"], urls=["https://www.instagram.com/nong_demo"]),
    club("자과축구", N, "스포츠분과", ["축구 훈련"]),
    club("양캠러닝", B, "스포츠분과", ["러닝"], pages=(36, 41)),
    club("소리밴드", N, "기악예술분과", ["밴드 합주 및 공연"]),
    club("나눔회", H, "봉사분과", ["교육 봉사"]),
    club("자과농구", N, "스포츠분과", ["농구 훈련"]),
    {"name": "", "campus": H},  # bad record: skipped and counted
    club("이상한캠", "제3캠퍼스", "스포츠분과", ["농구"]),  # bad campus: skipped
]


@pytest.fixture
def clubs_path(tmp_path):
    p = tmp_path / "clubs.json"
    p.write_text(json.dumps(CLUBS, ensure_ascii=False), encoding="utf-8")
    return p


def _notices(tmp_path, rows):
    db = store.open_db(tmp_path / "notices.db")
    for i, (title, posted) in enumerate(rows):
        store.upsert(
            db,
            {
                "source_id": "src_t",
                "url": f"https://www.skku.edu/notice/{i}",
                "title": title,
                "posted_at": posted,
                "body": "",
                "deadline": None,
                "deadline_certain": 0,
            },
            "n",
        )
    db.close()
    return NoticeStore(tmp_path / "notices.db")


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_FAKE_TODAY", TODAY.isoformat())
    monkeypatch.delenv("CP_ALLOW_PAID_LLM", raising=False)
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(tmp_path / "absent.json"))


def ctx(state=None, active=False):
    return FlowContext("u", "s", TODAY, active, state if state is not None else {}, {})


def flow(clubs_path, store_=None, verified=None):
    return ClubFlow(clubs_path=clubs_path, store=store_, verification=lambda: verified or {})


def test_starts_is_strict():
    f = ClubFlow()
    assert f.starts("인사캠에서 농구나 운동 동아리 추천해줘.")
    assert f.starts("자과캠 밴드 동아리 있어?")
    assert f.starts("운동 동아리 추천")
    assert f.starts("봉사 소모임 찾고 있어")
    assert not f.starts("농구 하고 싶어")  # no 동아리
    assert not f.starts("동아리방 위치")  # no recommend/search intent
    assert not f.starts("동아리 모집 공지 있어?")  # notices are the notice flow's business
    assert not f.starts("수강신청 언제야?")


def test_campus_and_field_ranking_basketball_first(clubs_path):
    r = flow(clubs_path).handle(ctx(), "인사캠에서 농구나 운동 동아리 추천해줘.")
    assert r.status == "answered"
    names = [line.split("**")[1] for line in r.text.splitlines() if line.startswith("- **")]
    assert names[0] == "농구사랑"
    assert set(names) == {"농구사랑", "테니스회", "양캠러닝"}  # 양 캠퍼스 included, 자연과학 clubs excluded
    assert "활동에 '농구' 포함" in r.text and "같은 스포츠분과 (소개에 '운동' 언급은 없음)" in r.text
    assert "2026 동아리 홍보책자" in r.text and "현재 모집 여부 미확인" in r.text
    titles = [t for t, _ in r.sources]
    assert "2026 동아리 홍보책자 p.35 (원본 비공개)" in titles
    assert all(u.startswith("book:clubs-2026#p") or u.startswith("https://www.instagram.com/") for _, u in r.sources)
    assert len({u for _, u in r.sources}) == len(r.sources)  # unique urls (UI key)
    assert ("농구사랑 인스타그램 (공개 SNS, 최신성 미확인)", "https://www.instagram.com/nong_demo") in r.sources
    assert r.calls["tools"] == ["clubs.booklet", "notices.verified"] and r.calls["llm"] == "none"


def test_natural_campus_band(clubs_path):
    r = flow(clubs_path).handle(ctx(), "자과캠 밴드 동아리 있어?")
    assert r.status == "answered" and "**소리밴드**" in r.text and "농구사랑" not in r.text


def test_missing_campus_asks_one_question_then_fills(clubs_path):
    f, st = flow(clubs_path), {}
    r = f.handle(ctx(st), "운동 동아리 추천")
    assert r.status == "ask" and "캠퍼스" in r.text and r.text.count("?") == 1
    r2 = f.handle(ctx(st, active=True), "자과캠")
    assert r2.status == "answered" and "**자과축구**" in r2.text and "**양캠러닝**" in r2.text


def test_missing_field_asks_only_for_field(clubs_path):
    f, st = flow(clubs_path), {}
    r = f.handle(ctx(st), "인사캠 동아리 추천해줘")
    assert r.status == "ask" and "분야" in r.text and "어느 캠퍼스" not in r.text and r.text.count("?") == 1
    r2 = f.handle(ctx(st, active=True), "봉사")
    assert r2.status == "answered" and "**나눔회**" in r2.text


def test_no_match_suggests_nearby(clubs_path):
    r = flow(clubs_path).handle(ctx(), "인사캠 로봇 동아리 추천해줘")
    assert r.status == "answered" and "찾지 못했어요" in r.text and "스포츠분과" in r.text


def test_missing_file_is_held(tmp_path):
    r = ClubFlow(clubs_path=tmp_path / "nope.json").handle(ctx(), "인사캠 농구 동아리 추천해줘")
    assert r.status == "held" and "clubs.json" in r.text and "CP_CLUBS_JSON" in r.text and "source_page" in r.text


def test_invalid_file_is_held(tmp_path):
    p = tmp_path / "clubs.json"
    p.write_text("{not json", encoding="utf-8")
    r = ClubFlow(clubs_path=p).handle(ctx(), "인사캠 농구 동아리 추천해줘")
    assert r.status == "held"


def test_followup_recruiting_only_among_shown(clubs_path, tmp_path):
    notices = _notices(
        tmp_path,
        [
            ("[농구사랑] 2027 신입 부원 모집 (~12/20)", "2026-12-01"),
            ("[테니스회] 신입 부원 모집 (~12/05)", "2026-11-25"),  # closed
            ("[자과농구] 신입 모집 (~12/30)", "2026-12-02"),  # open but never shown
        ],
    )
    verified = {
        "https://www.skku.edu/notice/0": {"ok": True, "deadline": "2026-12-20T23:59:00+09:00"},
        "https://www.skku.edu/notice/2": {"ok": True, "deadline": "2026-12-30T23:59:00+09:00"},
    }
    f, st = flow(clubs_path, notices, verified), {}
    f.handle(ctx(st), "인사캠에서 농구나 운동 동아리 추천해줘.")
    r = f.handle(ctx(st, active=True), "그중 지금 모집하는 곳 있어?")
    assert r.status == "answered"
    assert "농구사랑" in r.text and "2026-12-20" in r.text and "모집 중" in r.text
    assert "자과농구" not in r.text
    assert "테니스회" in r.text and "현재 모집 여부 미확인" in r.text
    assert ("[농구사랑] 2027 신입 부원 모집 (~12/20)", "https://www.skku.edu/notice/0") in r.sources
    assert r.deadline == "2026-12-20"


def test_open_but_unverified_notice_is_not_confirmed(clubs_path, tmp_path):
    notices = _notices(tmp_path, [("[농구사랑] 신입 부원 모집 (~12/20)", "2026-12-01")])
    f, st = flow(clubs_path, notices, {}), {}
    f.handle(ctx(st), "인사캠 농구 동아리 추천해줘")
    r = f.handle(ctx(st, active=True), "지원할 수 있어?")
    assert "**모집 중**" not in r.text and "검증 전" in r.text and r.deadline is None


def test_no_notices_all_unknown(clubs_path):
    f, st = flow(clubs_path), {}
    f.handle(ctx(st), "인사캠 농구 동아리 추천해줘")
    r = f.handle(ctx(st, active=True), "모집 중인 곳 있어?")
    assert "확인된 곳은 없어요" in r.text and "인스타그램" in r.text and r.deadline is None


def test_narrow_keeps_previous_candidates(clubs_path):
    f, st = flow(clubs_path), {}
    r = f.handle(ctx(st), "운동 동아리 추천해줘 캠퍼스 상관없어")
    assert "**자과축구**" in r.text and "**테니스회**" in r.text
    r2 = f.handle(ctx(st, active=True), "그중 인사캠만")
    assert "**테니스회**" in r2.text and "**양캠러닝**" in r2.text and "자과축구" not in r2.text
    r3 = f.handle(ctx(st, active=True), "그중 모집하는 곳 있어?")
    assert "자과축구" not in r3.text and "테니스회" in r3.text


def test_followup_requires_active_and_unrelated_is_none(clubs_path):
    f = flow(clubs_path)
    assert f.handle(ctx({}), "그중 지금 모집하는 곳 있어?") is None
    st = {}
    f.handle(ctx(st), "인사캠 농구 동아리 추천해줘")
    assert f.handle(ctx(st, active=True), "오늘 날씨 어때") is None


def test_router_new_conversation_is_not_followup(clubs_path):
    r = FlowRouter([flow(clubs_path)])
    assert r.handle("u", "s1", "인사캠 농구 동아리 추천해줘")[0] == "club"
    assert r.handle("u", "s1", "그중 지금 모집하는 곳 있어?")[0] == "club"
    assert r.handle("u", "s2", "그중 지금 모집하는 곳 있어?") is None


def test_llm_category_is_validated(clubs_path, monkeypatch):
    from app.features.chat.flows import llm

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda s, p: ({"category": "봉사분과"}, "used"))
    r = flow(clubs_path).handle(ctx(), "인사캠에서 어르신 돕는 동아리 추천해줘")
    assert r.status == "answered" and "**나눔회**" in r.text and r.calls["llm"] == "used"
    monkeypatch.setattr(llm, "ask_json", lambda s, p: ({"category": "가짜분과"}, "used"))
    r2 = flow(clubs_path).handle(ctx(), "인사캠에서 어르신 돕는 동아리 추천해줘")
    assert r2.status == "ask" and "분야" in r2.text


@pytest.mark.parametrize(
    "text",
    [
        "나한테 맞는 장학금 있어?",
        "오늘 뭐 해야 해?",
        "월요일 오전도 빼줘",
        "졸업까지 몇 학점 남았어?",
        "그중 제일 빠른 건?",
    ],
)
def test_active_but_other_topic_returns_none_and_changes_nothing(clubs_path, text):
    import copy

    f = flow(clubs_path)
    for first in ("인사캠 농구 동아리 추천해줘", "운동 동아리 추천"):  # answered, and pending ask
        st = {}
        f.handle(ctx(st), first)
        before = copy.deepcopy(st)
        assert f.handle(ctx(st, active=True), text) is None
        assert st == before
