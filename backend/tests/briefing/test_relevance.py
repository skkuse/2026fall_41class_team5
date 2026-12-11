"""Notice relevance: department/college scope from a registry fixture and interest topics from synthetic notices.
No network, no private data (the real-data smoke at the bottom is skipped unless private_data/notices.db exists)."""

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401
from tools.crawl import store  # noqa: E402

from app.features.briefing import relevance  # noqa: E402
from app.features.briefing.real_notices import real_rows  # noqa: E402
from app.features.briefing.scoring import rank_candidates, score_candidate  # noqa: E402
from app.features.notices import NoticeStore  # noqa: E402

TODAY = datetime.now(timezone(timedelta(hours=9))).date()


def _src(sid, name, scope, college, depts):
    return {"source_id": sid, "name": name, "scope": scope, "college": college, "department": depts}


REGISTRY = {
    "sources": [
        _src("src_school", "학교 공지", "학교 전체", "'-", []),
        _src("src_sw", "소프트웨어학과", "학과", "소프트웨어융합대학", ["소프트웨어학과"]),
        _src("src_chem", "화학과", "학과", "자연과학대학", ["화학과"]),
        _src("src_biz", "경영학과", "학과", "경영대학", ["경영학과"]),
        _src("src_swcol", "소프트웨어융합대학", "단과대", "소프트웨어융합대학", []),
    ]
}

NOTICES = [  # (source, title, body)
    ("src_school", "2027학년도 교내 장학금 신청 안내", "장학 신청 방법"),
    ("src_school", "인공지능 데이터 해커톤 참가자 모집", "AI 머신러닝 경진대회"),
    ("src_school", "[성균관대학교 화학과] 카이랄 소재 연구원 채용 공고", None),
    ("src_school", "공과대학(산업공학과) 박사 후 연구원 채용 안내", None),
    ("src_school", "도서관 겨울방학 이용 안내", "운영 시간 변경"),
    ("src_chem", "화학과 대학원 설명회", "화학 전공자 대상"),
    ("src_sw", "소프트웨어학과 졸업요건 안내", None),
    ("src_swcol", "소프트웨어융합대학 학생회 안내", None),
    ("src_school", "2027학년도 1학기 대계열 학과진입 안내", None),
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    reg_path = tmp_path / "sources.json"
    reg_path.write_text(json.dumps(REGISTRY), encoding="utf-8")
    db = store.open_db(tmp_path / "notices.db")
    for i, (sid, title, body) in enumerate(NOTICES):
        store.upsert(
            db,
            {
                "source_id": sid,
                "url": f"https://t.test/{i}",
                "title": title,
                "posted_at": TODAY.isoformat(),
                "body": body,
            },
            "n",
        )
    db.close()
    return NoticeStore(tmp_path / "notices.db"), relevance.registry(reg_path)


def _titles(env, user):
    notice_store, reg = env
    return [r["title"] for r in real_rows(user, TODAY, notice_store, reg)]


def _ranked(env, user, limit=4):
    notice_store, reg = env
    rows = real_rows(user, TODAY, notice_store, reg)
    scored = rank_candidates(rows, TODAY, limit=limit)
    by_id = {r["briefing_id"]: r for r in rows}
    return [(by_id[s.briefing_id]["title"], s.reason) for s in scored]


SW = {"department": "소프트웨어학과", "interests": []}


def test_other_department_notices_are_excluded(env):
    titles = _titles(env, {**SW, "interests": ["ai_data"]})
    assert not any("화학과" in t or "산업공학과" in t for t in titles)  # title names another dept / another college
    assert "화학과 대학원 설명회" not in titles  # a chemistry department board
    assert "소프트웨어학과 졸업요건 안내" in titles and "소프트웨어융합대학 학생회 안내" in titles
    assert "2027학년도 1학기 대계열 학과진입 안내" in titles  # "학과진입" is not a department name
    assert "도서관 겨울방학 이용 안내" in titles  # school-wide always eligible


def test_chemistry_user_sees_chemistry_and_not_software(env):
    titles = _titles(env, {"department": "화학과", "interests": []})
    assert "화학과 대학원 설명회" in titles
    assert "소프트웨어학과 졸업요건 안내" not in titles
    assert "소프트웨어융합대학 학생회 안내" not in titles


def test_unknown_department_is_neutral_not_invented(env):
    user = {"department": "컴퓨터공학과", "interests": []}  # not in the registry: no known college
    titles = _titles(env, user)
    assert len(titles) == len(NOTICES)  # nothing can be excluded without a known college
    notice_store, reg = env
    row = next(r for r in real_rows(user, TODAY, notice_store, reg) if "졸업요건" in r["title"])
    assert row["target_score"] == 0.4 and row["target_label"] is None  # neutral, never named in the reason


def test_department_beats_college_beats_school(env):
    notice_store, reg = env
    score = {r["title"]: r["target_score"] for r in real_rows(SW, TODAY, notice_store, reg)}
    assert (
        score["소프트웨어학과 졸업요건 안내"]
        > score["소프트웨어융합대학 학생회 안내"]
        > score["도서관 겨울방학 이용 안내"]
    )


def test_different_interests_give_different_top_lists(env):
    a = _ranked(env, {**SW, "interests": ["scholarship"]}, limit=2)
    b = _ranked(env, {**SW, "interests": ["ai_data"]}, limit=2)
    assert a[0][0] == "2027학년도 교내 장학금 신청 안내"
    assert b[0][0] == "인공지능 데이터 해커톤 참가자 모집"
    assert [t for t, _ in a] != [t for t, _ in b]
    assert "관심: 장학" in a[0][1] and "관심: AI·데이터" in b[0][1]


def test_reason_names_only_features_used(env):
    notice_store, reg = env
    user = {**SW, "interests": ["scholarship"]}
    rows = {r["title"]: r for r in real_rows(user, TODAY, notice_store, reg)}
    library = score_candidate(rows["도서관 겨울방학 이용 안내"], TODAY).reason
    assert "관심" not in library and "내 학과" not in library  # nothing matched => not claimed
    dept = score_candidate(rows["소프트웨어학과 졸업요건 안내"], TODAY).reason
    assert "내 학과 공지" in dept


def test_topic_tagging_is_word_bounded_and_title_beats_body():
    assert relevance.topic_tags("Email notice", None) == {}  # "ai" must not match inside "mail"
    assert relevance.topic_tags("AI 특강", None)["ai_data"] == "title"
    assert relevance.topic_tags("특강", "장학금 안내")["scholarship"] == "body"


def test_no_interests_is_neutral(env):
    notice_store, reg = env
    assert {r["interest_score"] for r in real_rows(SW, TODAY, notice_store, reg)} == {0.3}


REAL_DB = Path(__file__).resolve().parents[3] / "private_data" / "notices.db"


@pytest.mark.skipif(not REAL_DB.is_file(), reason="private_data/notices.db not present")
def test_real_data_smoke_prints_counts_and_scores_only(monkeypatch, capsys):
    monkeypatch.setenv("CP_NOTICES_DB", str(REAL_DB))
    notice_store = NoticeStore()
    out = {}
    for name, dept, interests in (
        ("sw+scholarship", "소프트웨어학과", ["scholarship"]),
        ("sw+ai", "소프트웨어학과", ["ai_data"]),
    ):
        rows = real_rows({"department": dept, "interests": interests}, date.today(), notice_store)
        top = rank_candidates(rows, date.today(), limit=4)
        by_id = {r["briefing_id"]: r for r in rows}
        out[name] = [(by_id[s.briefing_id]["title"], round(s.score, 3)) for s in top]
        assert not any("화학과" in t for t, _ in out[name])
    print({k: len(v) for k, v in out.items()})
    for k, v in out.items():
        for title, score in v:
            print(f"{k}: {score} {title}")
    assert out["sw+scholarship"] != out["sw+ai"]


def test_service_today_differs_by_interest_and_hides_other_departments(tmp_path, monkeypatch):
    from app.features.briefing.repo import BriefingRepository
    from app.features.briefing.service import Service
    from app.features.memory import db as memory_db

    reg_path = tmp_path / "sources.json"
    reg_path.write_text(json.dumps(REGISTRY), encoding="utf-8")
    monkeypatch.setenv("CP_SOURCE_REGISTRY", str(reg_path))
    db = store.open_db(tmp_path / "notices.db")
    for i, (sid, title, body) in enumerate(NOTICES):
        store.upsert(
            db,
            {
                "source_id": sid,
                "url": f"https://t.test/{i}",
                "title": title,
                "posted_at": TODAY.isoformat(),
                "body": body,
            },
            "n",
        )
    db.close()
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    monkeypatch.setenv("CP_DB", str(tmp_path / "mem.db"))
    memory_db.reset()
    c = memory_db.conn()
    for uid, interest in (("u-sch", "scholarship"), ("u-ai", "ai_data")):
        c.execute(
            "INSERT OR REPLACE INTO users(user_id,onboarding_done,department,interests) VALUES(?,1,?,?)",
            (uid, "소프트웨어학과", json.dumps([interest])),
        )
    c.commit()
    svc = Service(BriefingRepository(tmp_path / "briefing.db"))
    top = {u: [b.title for b in svc.today(u).briefings[:4]] for u in ("u-sch", "u-ai")}
    assert top["u-sch"] != top["u-ai"]
    assert top["u-sch"][0] == "2027학년도 교내 장학금 신청 안내" or "장학" in top["u-sch"][0]
    for titles in top.values():
        assert not any("화학과" in t or "산업공학과" in t for t in titles)
    cards = {b.title: b.reason for b in svc.today("u-ai").briefings}
    assert "관심: AI·데이터" in cards["인공지능 데이터 해커톤 참가자 모집"]
    named = {t for t, r in cards.items() if "관심: AI·데이터" in r}
    assert named == {"인공지능 데이터 해커톤 참가자 모집"}  # a feature is named only where it was used
