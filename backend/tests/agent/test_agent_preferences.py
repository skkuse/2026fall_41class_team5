"""Learned PreferenceStore weights reach the agent's course context and ranking (P1 task card FAIL item)."""

from datetime import date

from app.agent.tools.catalog import CatalogTool, load_user_context
from app.features.memory import db
from app.shared import preference_store


def _user(monkeypatch, tmp_path, user_id="u-a"):
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    db.reset()
    db.conn().execute(
        "INSERT INTO users(user_id,department,interests,onboarding_done) VALUES(?,?,?,1)",
        (user_id, "소프트웨어학과", "[]"),
    )
    db.conn().commit()


def test_saving_an_activity_changes_the_agent_context(monkeypatch, tmp_path):
    _user(monkeypatch, tmp_path)
    before = load_user_context("u-a")
    preference_store.record_event("u-a", 1, "save", None, ["career"], date(2026, 12, 3))
    after = load_user_context("u-a")
    assert after["preferenceWeights"] != before.get("preferenceWeights")
    assert after["preferenceWeights"]["tag:career"] > 0
    db.reset()


def test_context_holds_only_tag_weights_no_identity(monkeypatch, tmp_path):
    _user(monkeypatch, tmp_path)
    preference_store.record_event("u-a", 1, "save", "science_tech", ["ai_data"], date(2026, 12, 3))
    weights = load_user_context("u-a")["preferenceWeights"]
    assert weights and all(key.startswith("tag:") for key in weights)
    assert "u-a" not in repr(load_user_context("u-a"))
    db.reset()


def test_missing_user_has_empty_weights(monkeypatch, tmp_path):
    _user(monkeypatch, tmp_path)
    assert load_user_context("nobody")["preferenceWeights"] == {}
    db.reset()


def _first(context, question="수업 알려줘"):
    return CatalogTool().search(question, context)[0]["code"]


def test_learned_interest_ranks_matching_course_first(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    base = {"department": None, "interests": [], "completed": set()}
    assert _first({**base, "preferenceWeights": {}}) == "GEC1001"  # unchanged order without preferences
    assert _first({**base, "preferenceWeights": {"tag:ai_data": 0.8}}) == "SWE3011"
    assert _first({**base, "preferenceWeights": {"tag:software": 0.6, "tag:ai_data": 0.2}}) == "SWE3002"


def test_negative_or_unrelated_weights_do_not_reorder(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    base = {"department": None, "interests": [], "completed": set()}
    assert _first({**base, "preferenceWeights": {"tag:ai_data": -0.5, "tag:career": 0.9}}) == "GEC1001"


def test_explicit_course_match_still_beats_preferences(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "absent-catalog.db"))
    context = {"department": None, "interests": [], "completed": set(), "preferenceWeights": {"tag:ai_data": 0.9}}
    assert _first(context, "자료구조개론 수업 알려줘") == "SWE2015"
