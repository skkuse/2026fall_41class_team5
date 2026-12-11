"""Rule-based review summaries (FR-F5-10). Synthetic stats only; no raw review text exists here."""

import json

import pytest

from app.features.reviews import service as reviews


def _lec(lid, n, mean, kw=None):
    kw = kw or {}
    return {
        "catalog_lecture_id": lid,
        "course_name": "X",
        "professor": "Y",
        "review_count": n,
        "mean_rating": mean,
        "keyword_mentions": kw,
        "keyword_mention_share": {k: round(v / n, 3) for k, v in kw.items()} if n else {},
    }


@pytest.fixture()
def stats_dir(tmp_path, monkeypatch):
    lectures = {
        "lec:1": _lec("1", 40, 4.4, {"grade_generous": 14, "recommend": 12, "practice_lab": 10}),
        "lec:2": _lec("2", 30, 2.4, {"assignment": 20, "team_project": 15, "exam": 12, "grade_strict": 9}),
        "lec:3": _lec("3", 2, 5.0, {"recommend": 2}),
        "lec:4": _lec("4", 0, None),
    }
    (tmp_path / "review_stats.json").write_text(
        json.dumps({"label": "rule-based", "lectures": lectures, "export_contains_raw_text": False}),
        encoding="utf-8",
    )
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    reviews.reset_cache()
    yield tmp_path
    reviews.reset_cache()


def test_positive_summary_labelled_rule_based(stats_dir):
    s = reviews.summarize("1")
    assert s is not None and s.reviewCount == 40
    assert "규칙 기반" in s.summary and "40" in s.summary
    assert any("학점" in p for p in s.pros) and any("별점" in p for p in s.pros)
    assert s.cons == [] or all("과제" not in c for c in s.cons)


def test_heavy_course_has_cons_and_high_workload(stats_dir):
    s = reviews.summarize("2")
    assert s is not None
    assert any("과제" in c for c in s.cons) and any("별점" in c for c in s.cons)
    assert s.workload.startswith("높음")


def test_insufficient_reviews_shows_no_pros_cons(stats_dir):
    s = reviews.summarize("3")
    assert s is not None and s.reviewCount == 2
    assert "후기 부족" in s.summary and s.pros == [] and s.cons == [] and s.workload == "데이터 부족"


def test_zero_or_unknown_lecture_is_none_or_insufficient(stats_dir):
    assert reviews.summarize("999") is None
    assert reviews.summarize(None) is None
    zero = reviews.summarize("4")
    assert zero is None or zero.reviewCount == 0 and "후기 부족" in zero.summary


def test_missing_private_data_degrades(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path / "nope"))
    reviews.reset_cache()
    assert reviews.available() is False
    assert reviews.summarize("1") is None
    assert reviews.stats_for("1") is None


def test_never_exposes_raw_text(stats_dir):
    s = reviews.summarize("2")
    blob = s.model_dump_json()
    assert "text" not in json.loads(blob)  # only contract fields
    stats = json.loads((stats_dir / "review_stats.json").read_text(encoding="utf-8"))
    assert stats["export_contains_raw_text"] is False


def test_truncated_stats_file_does_not_crash(tmp_path, monkeypatch):
    (tmp_path / "review_stats.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    reviews.reset_cache()
    assert reviews.summarize("1") is None


def test_workload_carries_card_metrics(stats_dir):
    from app.features.reviews.service import METRICS_MARK, metrics

    row = {"review_count": 10, "mean_rating": 4.25, "keyword_mentions": {"assignment": 4, "exam": 6}}
    assert metrics(row) == f"{METRICS_MARK} 별점 4.2/5 · 과제 40% · 팀플 0% · 시험 60%"
    assert metrics({"review_count": 0}) == f"{METRICS_MARK} 과제 0% · 팀플 0% · 시험 0%"


def test_section_code_maps_to_lecture_id_for_catalogs_without_one(stats_dir):
    (stats_dir / "review_lecture_map.csv").write_text(
        "code,course_code,section,name,professor,lecture_id\nSWE3002-41,SWE3002,41,X,Y,1\n", encoding="utf-8"
    )
    reviews.reset_cache()
    assert reviews.lecture_for_section("SWE3002", "41") == "1"
    assert reviews.lecture_for_section("SWE3002", "42") is None and reviews.lecture_for_section(None, "41") is None
    assert reviews.summarize(reviews.lecture_for_section("SWE3002", "41")).reviewCount == 40
