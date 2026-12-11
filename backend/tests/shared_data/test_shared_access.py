from datetime import date

import pytest

from app.features.memory import db
from app.shared import preference_store, profile_store


def test_profile_and_preferences_are_user_scoped(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    db.reset()
    c = db.conn()
    c.execute("INSERT INTO users(user_id,department,interests) VALUES(?,?,?)", ("u-a", "소프트웨어학과", '["ai_data"]'))
    c.execute("INSERT INTO users(user_id,department,interests) VALUES(?,?,?)", ("u-b", "경영학과", '["career"]'))
    c.commit()
    assert profile_store.get("u-a").interests == ("ai_data",)
    assert profile_store.get("u-b").interests == ("career",)
    preference_store.init_onboarding("u-a", ["ai_data"], [], [], date(2026, 12, 3))
    assert "tag:ai_data" in preference_store.weights("u-a", date(2026, 12, 3))
    assert preference_store.weights("u-b", date(2026, 12, 3)) == {}
    db.reset()


def test_preference_change_reload_and_activity_event_are_shared(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    db.reset()
    db.conn().execute("INSERT INTO users(user_id) VALUES('u-a')")
    db.conn().commit()
    preference_store.init_onboarding("u-a", ["career"], [], [], date(2026, 12, 3))
    before = preference_store.weights("u-a", date(2026, 12, 3))["tag:career"]
    assert preference_store.record_event("u-a", 10, "save", None, ["career"], date(2026, 12, 3))
    assert preference_store.weights("u-a", date(2026, 12, 3))["tag:career"] > before
    db.reset()


def test_preference_save_changes_activity_shared_context(tmp_path, monkeypatch):
    """Synthetic propagation contract: activity observes the canonical PreferenceStore."""
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    db.reset()
    db.conn().execute(
        "INSERT INTO users(user_id,department,interests,onboarding_done) VALUES(?,?,?,1)",
        ("u-a", "소프트웨어학과", '["career"]'),
    )
    db.conn().commit()

    from app.features.activity import catalog, ranking

    today = date(2026, 12, 3)
    candidate = next(c for c in catalog.candidates(today) if "career" in c.tags)
    before = preference_store.weights("u-a", today)
    before_score = ranking.score(candidate, ranking.UserContext(set(), "natural", before), today)
    assert preference_store.record_event("u-a", candidate.id, "save", candidate.division, ["career"], today)
    after = preference_store.weights("u-a", today)
    after_score = ranking.score(candidate, ranking.UserContext(set(), "natural", after), today)
    assert after["tag:career"] > before.get("tag:career", 0)
    assert after_score > before_score
    db.reset()


@pytest.mark.xfail(
    strict=False, reason="P1: agent catalog context currently reads profile interests, not PreferenceStore"
)
def test_preference_save_changes_agent_context(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    db.reset()
    db.conn().execute(
        "INSERT INTO users(user_id,department,interests,onboarding_done) VALUES(?,?,?,1)",
        ("u-a", "소프트웨어학과", "[]"),
    )
    db.conn().commit()
    from app.agent.tools.catalog import load_user_context

    before = load_user_context("u-a")
    preference_store.record_event("u-a", 1, "save", None, ["career"], date(2026, 12, 3))
    after = load_user_context("u-a")
    assert after.get("preferenceWeights") != before.get("preferenceWeights")
    db.reset()


@pytest.mark.xfail(strict=False, reason="P2: briefing scoring currently uses row interest_score, not PreferenceStore")
def test_preference_save_changes_todays_pick_ranking(tmp_path, monkeypatch):
    """Expected propagation test kept visible until P2 wires PreferenceStore into scoring."""
    monkeypatch.setenv("CP_DB", str(tmp_path / "shared.sqlite"))
    db.reset()
    db.conn().execute(
        "INSERT INTO users(user_id,department,interests,onboarding_done) VALUES(?,?,?,1)",
        ("u-a", "소프트웨어학과", "[]"),
    )
    db.conn().commit()
    from app.features.briefing.repo import BriefingRepository
    from app.features.briefing.service import Service

    repo = BriefingRepository(tmp_path / "briefing.sqlite")
    service = Service(repo)
    before = [card.briefingId for card in service.today("u-a").briefings]
    preference_store.record_event("u-a", 1, "save", None, ["career"], date(2026, 12, 3))
    after = [card.briefingId for card in service.today("u-a").briefings]
    assert after != before
    db.reset()


def test_shared_layer_preserves_course_section_and_notice_source_contracts():
    # These relationships are owned by ingest/read-only repositories and are
    # asserted statically here so the shared layer cannot invent alternate IDs.
    from pathlib import Path

    sql = (Path(__file__).resolve().parents[2] / "migrations" / "0002_sdd_core.sql").read_text()
    assert "course_id    VARCHAR(40)    PRIMARY KEY" in sql
    assert "course_id    VARCHAR(40) NOT NULL REFERENCES courses(course_id)" in sql
    assert "source_site      BIGINT        NOT NULL REFERENCES crawl_targets(target_id)" in sql


def test_fake_today_freezes_synthetic_clock(monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-03")
    from app.fakes import state

    assert state.today().isoformat() == "2026-12-03"
    assert state.day_offset(2) == "2026-12-05"
