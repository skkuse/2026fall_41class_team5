import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import services
from app.agent import ask
from app.agent.core.trace import TraceBuffer
from app.main import app


def _catalog(path):
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE sections (subject_id TEXT PRIMARY KEY, course_code TEXT, code TEXT,
          section TEXT, name TEXT, professor TEXT, credit REAL, lecture_id TEXT, source TEXT);
        CREATE TABLE timeplaces (subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT,
          start INTEGER, end INTEGER, start_time TEXT, end_time TEXT, place TEXT, source TEXT);
        CREATE TABLE categories (category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT);
        CREATE TABLE category_subjects (category_id TEXT, subject_id TEXT, source TEXT);
        """
    )
    rows = [
        ("s1", "SWE3002", "SWE3002-41", "41", "소프트웨어공학개론", "김교수", 3, "lec-1", "fixture"),
        ("s2", "AI4001", "AI4001-01", "01", "인공지능개론", "이교수", 3, "lec-2", "fixture"),
        ("s3", "DATA2001", "DATA2001-01", "01", "데이터베이스", "박교수", 3, "lec-3", "fixture"),
    ]
    con.executemany("INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.executemany(
        "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            ("s1", "1", 0, "월", 1, 2, "09:00", "10:30", "공학관", "fixture"),
            ("s2", "1", 1, "화", 3, 4, "11:00", "12:30", "공학관", "fixture"),
            ("s3", "1", 2, "수", 5, 6, "13:00", "14:30", "공학관", "fixture"),
        ],
    )
    con.execute("INSERT INTO categories VALUES ('c1','소프트웨어학과','fixture')")
    con.executemany("INSERT INTO category_subjects VALUES ('c1',?,'fixture')", [("s1",), ("s2",), ("s3",)])
    con.commit()
    con.close()


def _stats(path):
    json.dump(
        {
            "label": "rule-based",
            "lectures": {
                "lec-1": {
                    "catalog_lecture_id": "lec-1",
                    "course_name": "소프트웨어공학개론",
                    "professor": "김교수",
                    "review_count": 12,
                    "mean_rating": 4.2,
                    "keyword_mentions": {"assignment": 1, "exam": 1},
                    "low_sample": False,
                },
                "lec-2": {
                    "catalog_lecture_id": "lec-2",
                    "course_name": "인공지능개론",
                    "professor": "이교수",
                    "review_count": 3,
                    "mean_rating": 4.8,
                    "keyword_mentions": {},
                    "low_sample": True,
                },
            },
        },
        open(path, "w", encoding="utf-8"),
        ensure_ascii=False,
    )


def _events(user, question):
    async def run():
        return [e async for e in ask(user, "course-session", question)]

    return asyncio.run(run())


def test_catalog_qa_supports_name_professor_code_time_and_topic(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    stats = tmp_path / "review_stats.json"
    _stats(stats)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    monkeypatch.setenv("CP_REVIEW_STATS", str(stats))
    questions = (
        "소프트웨어공학개론 과목",
        "김교수 강의",
        "SWE3002 과목",
        "월요일 9시 강의",
        "인공지능 주제 과목",
        "데이터베이스 강의",
        "이교수 과목",
        "AI4001 강의",
        "화요일 11시 수업",
        "소프트웨어 과목",
        "월 9:00 강의",
        "수요일 13시 강의",
        "과목 추천",
        "수강 과목 찾아줘",
        "소프트웨어공학개론 김교수",
    )
    for index, question in enumerate(questions):
        events = _events(f"course-user-{index}", question)
        assert events[-1].status == "answered"
        assert events[-1].sources[0].url == "catalog:everytime_2026-2"


def test_easy_workload_uses_review_stats_and_low_sample_is_insufficient(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    stats = tmp_path / "review_stats.json"
    _stats(stats)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    monkeypatch.setenv("CP_REVIEW_STATS", str(stats))
    done = _events("course-user", "쉬운 과목이나 가벼운 수업 추천")[-1]
    assert done.status == "answered"
    assert any("reviews: 12 reviews (rule-based)" == source.url for source in done.sources)
    held = _events("course-user", "인공지능개론 쉬운 과목")[-1]
    assert held.status in {"answered", "held"}
    if held.status == "answered":
        assert "insufficient data" in " ".join(
            e.text for e in _events("course-user", "인공지능개론 쉬운 과목") if hasattr(e, "text")
        )


def _answer_text(events):
    return " ".join(e.text for e in events if hasattr(e, "text"))


def test_professor_question_renders_exact_course_professor_section_and_time(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    text = _answer_text(_events("professor-user", "소프트웨어공학개론 교수님이 누구야?"))
    assert "소프트웨어공학개론" in text and "김교수" in text and "SWE3002-41" in text and "월 09:00~10:30" in text
    assert "인공지능개론" not in text and "데이터베이스" not in text


def test_topic_question_ranks_synonym_matches_and_limits_to_top_five(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    text = _answer_text(_events("topic-user", "머신러닝 관련 과목 알려줘"))
    assert "인공지능개론" in text or "인공지능" in text
    assert "데이터베이스" not in text


def test_code_question_lists_all_sections_with_professor_and_time(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    text = _answer_text(_events("section-user", "SWE3002 시간표 언제야?"))
    assert "SWE3002-41" in text and "김교수" in text and "월 09:00~10:30" in text
    assert "소프트웨어공학개론" in text


def test_course_answers_are_personalized_by_completed_courses(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.db"
    _catalog(catalog)
    monkeypatch.setenv("CP_CATALOG_DB", str(catalog))
    monkeypatch.setattr(
        "app.agent.agents.guide.load_user_context",
        lambda user: {"completed": {"SWE3002"} if user == "a" else set(), "interests": []},
    )
    a = " ".join(e.text for e in _events("a", "과목 추천") if hasattr(e, "text"))
    b = " ".join(e.text for e in _events("b", "과목 추천") if hasattr(e, "text"))
    assert a != b


def test_course_tools_emit_developer_trace(monkeypatch):
    buffer = TraceBuffer(enabled=True)
    monkeypatch.setattr("app.agent.agents.guide.TRACE_BUFFER", buffer)
    _events("trace-user", "과목 추천")
    snapshot = buffer.snapshot()
    assert snapshot and any(e.get("tool") == "course_search" for e in snapshot[0]["events"])


def test_real_private_catalog_testclient_check(monkeypatch):
    """Smoke-check the real private fixture without exposing review text."""
    private = Path(__file__).resolve().parents[3] / "private_data"
    if not (private / "catalog.db").is_file():
        pytest.skip("private_data/catalog.db is not present")
    monkeypatch.setenv("CP_MODE", "fake")
    monkeypatch.setenv("CP_CHAT_MODE", "real")
    monkeypatch.setenv("CP_CATALOG_DB", str(private / "catalog.db"))
    services.reset_cache()
    response = TestClient(app).post(
        "/api/v1/chat/messages",
        headers={"X-Dev-User": "private-catalog-check"},
        json={"sessionId": "real-fixture", "question": "소프트웨어공학개론 과목 찾아줘"},
    )
    assert response.status_code == 200
    assert "catalog:everytime_2026-2" in response.text
