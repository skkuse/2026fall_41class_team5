"""Ranking-quality evaluation (FR-F5-03 interest + department relevance) on a SYNTHETIC catalog.

Each case = (student profile -> expected course ordering facts). Fixture course names mirror the
failure seen on real data (소프트웨어학과 + '인공지능' returned cross-listed semiconductor and
foreign-language courses) but contain no real student/review data.
"""

import json
import sqlite3

import pytest

from app.features.reviews import service as reviews
from app.features.timetable import catalog_source, ranking
from app.features.timetable.models import SolverRequest
from app.features.timetable.solver import solve

SCHEMA = """
CREATE TABLE courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT, professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL);
CREATE TABLE timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER, start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
CREATE TABLE categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
CREATE TABLE category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL, PRIMARY KEY(category_id, subject_id));
"""
# (code, name, dept categories it belongs to). Each gets its own non-overlapping time block.
ROWS = [
    ("SWE3011", "인공지능개론", ["SW"]),
    ("SWE3032", "인공지능프로젝트", ["SW"]),
    ("SWE3020", "데이터베이스", ["SW"]),
    ("SWE2015", "자료구조", ["SW"]),
    ("SWE3050", "소프트웨어공학개론", ["SW"]),
    ("SWE3099", "인공지능특강", ["SW"]),
    ("SWE7001", "인공지능특론", ["SW"]),  # graduate level
    ("SEE4002", "인공지능반도체공정기술", ["SW"]),  # cross-listed, other department
    ("ICE3052", "자율주행인공지능및제어", ["SW"]),  # cross-listed
    ("GER3041", "AI와언어교육", ["SW"]),  # cross-listed, NOT general education (GER != GE?)
    ("GEDH117", "인간본성과AI윤리", []),  # general education, AI
    ("GEDW027", "AI와학술적글쓰기", []),  # general education, AI
    ("GEDN001", "철학의이해", []),  # general education, no interest match
    ("BUS2001", "데이터마케팅", ["BIZ"]),
    ("BUS2002", "경영학원론", ["BIZ"]),
    ("BUS3003", "인공지능마케팅", ["BIZ"]),
]


def _build(path, lecture_ids=None):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO categories VALUES ('SW','소프트웨어학과','t'),('BIZ','경영학과','t')")
    days = [0, 1, 2, 3, 4]
    for i, (code, name, depts) in enumerate(ROWS):
        sid = str(100 + i)
        con.execute("INSERT OR IGNORE INTO courses VALUES (?,?,?)", (code, name, "t"))
        lec = (lecture_ids or {}).get(code, str(5000 + i))
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, code, f"{code}-01", "01", name, "교수A", 3, lec, "t"),
        )
        start = ["09:00", "10:30", "12:00", "13:30"][i % 4]
        end = ["10:15", "11:45", "13:15", "14:45"][i % 4]
        con.execute(
            "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
            (sid, "1", days[i % 5], "x", 0, 0, start, end, "1", "t"),
        )
        for d in depts:
            con.execute("INSERT INTO category_subjects VALUES (?,?,?)", (d, sid, "t"))
    con.commit()
    con.close()


@pytest.fixture()
def pool_for(tmp_path, monkeypatch):
    db = tmp_path / "catalog.db"
    _build(db)
    monkeypatch.setenv("CP_CATALOG_DB", str(db))
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path / "none"))
    reviews.reset_cache()

    def get(dept):
        pool = catalog_source.load_pool(dept)
        assert pool is not None
        return list(pool.courses)

    return get


def names(courses):
    return [c.name for c in courses]


def order(pool, interests):
    return names(ranking.rank_courses(pool, interests))


def test_01_home_ai_course_is_first_for_ai_interest(pool_for):
    assert order(pool_for("소프트웨어학과"), ["ai"])[0] in {"인공지능개론", "인공지능프로젝트"}


def test_02_cross_listed_semiconductor_below_home_and_ge_ai(pool_for):
    o = order(pool_for("소프트웨어학과"), ["ai"])
    assert o.index("인공지능개론") < o.index("인공지능반도체공정기술")
    assert o.index("인간본성과AI윤리") < o.index("인공지능반도체공정기술")


def test_03_foreign_language_course_is_not_general_education(pool_for):
    pool = pool_for("소프트웨어학과")
    ger = next(c for c in pool if c.code == "GER3041")
    assert ger.tier == "cross"
    o = order(pool, ["ai"])
    assert o.index("인간본성과AI윤리") < o.index("AI와언어교육")


def test_04_graduate_courses_are_never_candidates(pool_for):
    assert "인공지능특론" not in names(pool_for("소프트웨어학과"))


def test_05_special_lecture_ranks_below_regular_course_same_topic(pool_for):
    o = order(pool_for("소프트웨어학과"), ["ai"])
    assert o.index("인공지능개론") < o.index("인공지능특강")


def test_06_no_interest_prefers_home_department(pool_for):
    o = order(pool_for("소프트웨어학과"), [])
    home = {"인공지능개론", "인공지능프로젝트", "데이터베이스", "자료구조", "소프트웨어공학개론", "인공지능특강"}
    assert set(o[:5]) <= home


def test_07_data_interest_puts_data_courses_first_among_home(pool_for):
    o = order(pool_for("소프트웨어학과"), ["data"])
    assert set(o[:2]) == {"데이터베이스", "자료구조"}


def test_08_business_student_gets_business_courses_first(pool_for):
    o = order(pool_for("경영학과"), ["data"])
    assert o[0] == "데이터마케팅"
    assert "인공지능개론" not in o  # other department's major is not a candidate


def test_09_ge_with_interest_beats_ge_without(pool_for):
    o = order(pool_for("소프트웨어학과"), ["ai"])
    assert o.index("인간본성과AI윤리") < o.index("철학의이해")


def test_10_unknown_department_still_ranks_ge_over_cross(pool_for):
    o = order(pool_for("없는학과"), ["ai"])
    assert o[0] in {"인간본성과AI윤리", "AI와학술적글쓰기"}
    assert "AI와언어교육" not in o and "인공지능개론" not in o


def test_11_ranking_is_deterministic(pool_for):
    pool = pool_for("소프트웨어학과")
    assert order(pool, ["ai"]) == order(list(reversed(pool)), ["ai"])


def test_12_solver_plan_for_ai_interest_prefers_home_and_ge_over_cross(pool_for):
    pool = pool_for("소프트웨어학과")
    plans = solve(pool, SolverRequest(min_credits=9, max_credits=9, interests=("ai",)))
    chosen = {c.name for c in plans[0].courses}
    assert "인공지능개론" in chosen
    assert not chosen & {"인공지능반도체공정기술", "AI와언어교육"}


def test_13_review_boost_orders_equal_courses_and_needs_min_reviews(tmp_path, monkeypatch):
    db = tmp_path / "catalog.db"
    _build(db, {"SWE3011": "L1", "SWE3032": "L2"})
    monkeypatch.setenv("CP_CATALOG_DB", str(db))
    mk = lambda lid, n, mean: {
        "catalog_lecture_id": lid,
        "review_count": n,
        "mean_rating": mean,
        "keyword_mentions": {},
    }  # noqa: E731
    stats = {"lectures": {"a": mk("L1", 2, 5.0), "b": mk("L2", 30, 4.6)}, "export_contains_raw_text": False}
    (tmp_path / "review_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    reviews.reset_cache()
    pool = list(catalog_source.load_pool("소프트웨어학과").courses)
    by = {c.code: c for c in pool}
    assert by["SWE3011"].rank < by["SWE3032"].rank  # 2 reviews = no boost; 30 good reviews = boost
    assert by["SWE3032"].lecture_id == "L2"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import services
    from app.features.memory import db
    from app.main import create_app

    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "t.sqlite"))
    services.reset_cache()
    db.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


def test_14_generate_fills_review_summary_from_stats(tmp_path, monkeypatch, client):
    db = tmp_path / "catalog.db"
    _build(db, {"SWE3011": "L1"})
    monkeypatch.setenv("CP_CATALOG_DB", str(db))
    row = {"catalog_lecture_id": "L1", "review_count": 12, "mean_rating": 4.2, "keyword_mentions": {"assignment": 9}}
    (tmp_path / "review_stats.json").write_text(json.dumps({"lectures": {"a": row}}), encoding="utf-8")
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    reviews.reset_cache()
    h = {"X-Dev-User": "u-rank"}
    body = client.post(
        "/api/v1/timetables/generate",
        headers=h,
        json={
            "semester": "2027-1",
            "request": "인공지능 수업 듣고 싶어요",
            "conditions": {"minCredits": 6, "maxCredits": 9},
            "residence": "commute",
        },
    ).json()
    assert body["status"] == "ok", body
    courses = [c for p in body["plans"] for c in p["courses"]]
    ai = next(c for c in courses if c["courseCode"] == "SWE3011")
    assert ai["reviewSummary"]["reviewCount"] == 12 and "규칙 기반" in ai["reviewSummary"]["summary"]
    others = [c for c in courses if c["courseCode"] != "SWE3011"]
    assert all(c["reviewSummary"] is None for c in others)
