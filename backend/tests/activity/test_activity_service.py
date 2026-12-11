import pytest
from fastapi.testclient import TestClient

from app import services
from app.features.memory import db
from app.main import app


@pytest.fixture
def real(monkeypatch, tmp_path):
    for f in ("PROFILE", "ACTIVITY"):
        monkeypatch.setenv(f"CP_{f}_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "cp.db"))
    db.reset()
    services.reset_cache()
    yield TestClient(app)
    db.reset()
    services.reset_cache()


API = "/api/v1"


def recs(c, **q):
    return c.get(f"{API}/activities/recommendations", params=q).json()


def ids(r):
    return [a["activityId"] for a in r["activities"]]


def onboard(c):
    from datetime import date

    c.post(
        f"{API}/onboarding/complete",
        json={
            "department": "소프트웨어학과",
            "admissionYear": date.today().year - 1,
            "residence": "dorm",
            "interests": ["software"],
        },
    )


def test_seed_has_at_least_50():
    from app.features.activity import catalog

    assert len(catalog.candidates(__import__("datetime").date.today())) >= 50


def test_first_run_needs_divisions_and_hides_clubs(real):
    r = recs(real)
    assert r["needsClubDivisions"] is True and r["activities"]
    assert all(a["category"] != "club" for a in r["activities"])


def test_divisions_unlock_clubs_and_rank_first(real):
    resp = real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]}).json()
    assert resp["preferenceInitialized"] is True
    r = recs(real)
    assert r["needsClubDivisions"] is False
    clubs = [a for a in r["activities"] if a["category"] == "club"]
    assert clubs and clubs[0]["division"] == "science_tech"
    assert recs(real, category="club")["activities"][0]["division"] == "science_tech"


def test_feedback_changes_next_order(real):
    from app.features.activity import catalog

    real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech", "sports"]})
    before = ids(recs(real, category="external"))
    top = before[0]
    tags = set(catalog.raw(top)["tags"])
    rest = before[1:]
    sibling = next(i for i in rest[2:] if tags & set(catalog.raw(i)["tags"]))
    r = real.post(f"{API}/activities/{top}/feedback", json={"type": "participate"})
    assert r.status_code == 201 and r.json()["preferenceUpdated"] is True
    assert (
        real.post(f"{API}/activities/{top}/feedback", json={"type": "participate"}).json()["preferenceUpdated"] is False
    )
    after = ids(recs(real, category="external"))
    assert top not in after
    assert after.index(sibling) <= rest.index(sibling)  # never drops
    from datetime import date

    from app.features.activity import ranking
    from app.features.memory import preferences

    cand = next(c for c in catalog.candidates(date.today()) if c.id == sibling)
    ctx = ranking.UserContext(set(), None, {}, {})
    boosted = ranking.UserContext(set(), None, preferences.weights("demo-user"), {})
    assert ranking.score(cand, boosted, date.today()) > ranking.score(cand, ctx, date.today())
    nxt = after[0]
    real.post(f"{API}/activities/{nxt}/feedback", json={"type": "not_interested"})
    assert nxt not in ids(recs(real, category="external"))


def test_not_interested_lowers_sibling_division_rank(real):
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["sports", "hobby"]})
    clubs = recs(real, category="club")["activities"]
    first_div = clubs[0]["division"]
    for a in [x for x in clubs if x["division"] == first_div][:2]:
        real.post(f"{API}/activities/{a['activityId']}/feedback", json={"type": "not_interested"})
    after = recs(real, category="club")["activities"]
    assert after[0]["division"] != first_div


def test_participate_excluded_and_in_history_and_boosts(real):
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["hobby"]})
    a = recs(real, category="club")["activities"][0]["activityId"]
    real.post(f"{API}/activities/{a}/feedback", json={"type": "participate"})
    assert a not in ids(recs(real))
    h = real.get(f"{API}/activities/history").json()
    assert [p["activityId"] for p in h["participated"]] == [a]


def test_history_saved(real):
    a = ids(recs(real))[0]
    real.post(f"{API}/activities/{a}/feedback", json={"type": "save"})
    h = real.get(f"{API}/activities/history").json()
    assert [s["activityId"] for s in h["saved"]] == [a]


def test_no_deadline_club_kept_and_labelled(real):
    real.put(
        f"{API}/activities/club-divisions",
        json={
            "divisions": [
                "performing_arts",
                "instrumental",
                "culture_creation",
                "hobby",
                "sports",
                "religion",
                "academic_social",
                "volunteer",
                "science_tech",
            ]
        },
    )
    open_ended = [a for a in recs(real, category="club")["activities"] if a["recruitEnd"] is None]
    assert open_ended and all("상시" in a["reason"] or a["reason"] for a in open_ended)


def test_detail_and_open_event_and_my_feedback(real):
    a = ids(recs(real))[0]
    d = real.get(f"{API}/activities/{a}").json()
    assert d["myFeedback"] is None and d["description"]
    real.post(f"{API}/activities/{a}/feedback", json={"type": "save"})
    assert real.get(f"{API}/activities/{a}").json()["myFeedback"] == "save"
    assert real.get(f"{API}/activities/999999").status_code == 404
    assert real.post(f"{API}/activities/999999/feedback", json={"type": "save"}).status_code == 404


def test_validation_and_isolation(real):
    assert real.get(f"{API}/activities/recommendations?category=nope").status_code == 400
    assert real.put(f"{API}/activities/club-divisions", json={"divisions": []}).status_code == 400
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["sports"]})
    other = real.get(f"{API}/activities/recommendations", headers={"X-Dev-User": "other"}).json()
    assert other["needsClubDivisions"] is True


def test_profile_shows_club_divisions(real):
    onboard(real)
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["sports"]})
    assert real.get(f"{API}/profile").json()["clubDivisions"] == ["sports"]


def test_real_catalog_affiliations_and_fake_separation(real, monkeypatch):
    from datetime import date
    from typing import get_args

    from app.contracts.common import ClubDivision
    from app.features.activity import catalog

    clubs = [item for item in catalog.candidates(date.today()) if item.category == "club"]
    assert len(clubs) == 96
    assert sum(len(item.affiliations) for item in clubs) == 98
    assert {division for item in clubs for division, _ in item.affiliations} == set(get_args(ClubDivision))
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["academic_social", "volunteer"]})
    cards = recs(real, category="club")["activities"]
    assert len(cards) == len({card["activityId"] for card in cards}) == 96
    assert all(card["needsCheck"] and card["recruitEnd"] is None for card in cards)
    assert not any(term in card["reason"] for card in cards for term in ("상시 모집", "마감", "인기"))
    for division in ("academic_social", "volunteer"):
        assert any(
            c["name"] == "KUSA" and c["division"] == division
            for c in recs(real, category="club", division=division)["activities"]
        )
    monkeypatch.setenv("CP_ACTIVITY_MODE", "fake")
    services.reset_cache()
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]})
    fake_ids = set(ids(recs(real, category="club")))
    assert fake_ids.isdisjoint(c.id for c in clubs)
    assert 101 in fake_ids


def test_real_activity_details_and_feedback(real):
    from app.features.memory import preferences

    onboard(real)
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]})
    cards = recs(real, category="club")["activities"]
    assert cards[0]["name"] == "CoMit"
    activity_id = cards[0]["activityId"]
    detail = real.get(f"{API}/activities/{activity_id}").json()
    assert detail["applyUrl"] is None and "@skku_comit" in detail["meetingInfo"]
    assert "03312" in detail["meetingInfo"]
    assert preferences.weights("demo-user")["tag:software"] > 0
    url = f"{API}/activities/{activity_id}/feedback"
    assert real.post(url, json={"type": "save"}).json()["alertRegistered"] is False
    assert real.post(url, json={"type": "save"}).json()["preferenceUpdated"] is False
    assert real.post(url, json={"type": "participate"}).status_code == 201
    assert activity_id not in ids(recs(real, category="club"))
    assert activity_id in [item["activityId"] for item in real.get(f"{API}/activities/history").json()["participated"]]


@pytest.mark.parametrize("operation", ["divisions", "feedback"])
def test_atomic_activity_updates(real, monkeypatch, operation):
    from app.features.memory import preferences

    onboard(real)
    path = f"{API}/activities/club-divisions"
    assert real.put(path, json={"divisions": ["science_tech"]}).status_code == 200
    top = ids(recs(real, category="club"))[0]
    old_weights = preferences.weights("demo-user")
    client = TestClient(app, raise_server_exceptions=False)
    with monkeypatch.context() as patch:
        fn = "_sync_seeds" if operation == "divisions" else "_bump"
        original = getattr(preferences, fn)

        def fail_after_write(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("synthetic preference write failure")

        patch.setattr(preferences, fn, fail_after_write)
        failed = (
            client.put(path, json={"divisions": ["volunteer"]})
            if operation == "divisions"
            else client.post(f"{API}/activities/{top}/feedback", json={"type": "save"})
        )
        assert failed.status_code == 500

    db.reset()
    services.reset_cache()
    assert preferences.weights("demo-user") == old_weights
    assert real.get(f"{API}/profile").json()["clubDivisions"] == ["science_tech"]
    assert real.get(f"{API}/activities/history").json()["saved"] == []
    assert not db.conn().execute("SELECT 1 FROM pref_events WHERE activity_id=?", (top,)).fetchone()
    if operation == "divisions":
        assert real.put(path, json={"divisions": ["volunteer", "sports"]}).status_code == 200
        assert real.get(f"{API}/profile").json()["clubDivisions"] == ["sports", "volunteer"]
    else:
        assert real.post(f"{API}/activities/{top}/feedback", json={"type": "save"}).json()["preferenceUpdated"] is True


def test_real_catalog_failure_does_not_fall_back(real, monkeypatch, tmp_path):
    from app.features.activity import catalog

    catalog._official.cache_clear()
    monkeypatch.setattr(catalog, "_CLUBS", tmp_path / "missing.json")
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["sports"]})
    result = real.get(f"{API}/activities/recommendations", params={"category": "club"})
    assert result.status_code == 503 and result.json()["error"]["code"] == "ACTIVITY_CATALOG_UNAVAILABLE"
    assert all(card["name"].startswith("[시연용]") for card in recs(real, category="external")["activities"])


def test_campus_and_onboarding_tag_signals(real):
    from datetime import date

    from app.features.activity import catalog, ranking
    from app.features.activity.service import Service
    from app.features.memory import preferences

    by_name = {c.name: c for c in catalog.candidates(date.today(), "club")}
    for uid, department in (("natural-user", "약학과"), ("humanities-user", "철학과")):
        headers = {"X-Dev-User": uid}
        profile = {
            "department": department, "admissionYear": date.today().year, "residence": "dorm",
            "interests": ["software"], "hobbies": ["music"], "goals": ["contest"],
        }  # fmt: skip
        assert real.post(f"{API}/onboarding/complete", headers=headers, json=profile).status_code == 200
        assert (
            real.put(
                f"{API}/activities/club-divisions", headers=headers, json={"divisions": ["sports", "science_tech"]}
            ).status_code
            == 200
        )
    a = Service()._context("natural-user", date.today())
    b = Service()._context("humanities-user", date.today())
    assert a.campus == "natural" and b.campus == "humanities"
    assert ranking.score(by_name["SBA"], a, date.today()) > ranking.score(by_name["농성회"], a, date.today())
    assert ranking.score(by_name["농성회"], b, date.today()) > ranking.score(by_name["SBA"], b, date.today())
    for name, tag, group in (
        ("CoMit", "software", "interests"),
        ("밴드CT", "music", "hobbies"),
        ("HEVEN", "contest", "goals"),
    ):
        assert ranking.explain(by_name[name], a, date.today()).parts["interest"] == pytest.approx(
            (1 + preferences.config()["onboarding"][group]) / 2
        )
        assert f"tag:{tag}" in a.weights


def test_division_replacement_after_reconnect_preserves_learned_weights_and_legacy_ids(real):
    from app.features.memory import preferences

    onboard(real)
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["sports", "science_tech"]})
    club_id = ids(recs(real, category="club"))[0]
    assert real.post(f"{API}/activities/{club_id}/feedback", json={"type": "save"}).status_code == 201
    db.conn().execute(
        "INSERT INTO feedback(user_id,activity_id,type,at) VALUES(?,?,?,?)", ("demo-user", 130, "save", "2026-12-01")
    )
    db.conn().commit()
    before = preferences.weights("demo-user")
    assert real.put(f"{API}/activities/club-divisions", json={"divisions": ["volunteer", "hobby"]}).status_code == 200
    db.reset()
    services.reset_cache()
    assert real.get(f"{API}/profile").json()["clubDivisions"] == ["hobby", "volunteer"]
    assert preferences.weights("demo-user")["tag:software"] == before["tag:software"]
    assert not preferences.weights("other")
    saved = {row["activityId"]: row["name"] for row in real.get(f"{API}/activities/history").json()["saved"]}
    assert saved[130].startswith("[시연용]") and club_id in saved
    assert 130 not in ids(recs(real, category="club"))
    assert real.post(f"{API}/activities/130/feedback", json={"type": "save"}).status_code == 404
    assert recs(real, category="club")["activities"][0]["division"] in {"volunteer", "hobby"}


def test_real_club_not_interested_updates_weight_and_hides_club(real):
    from app.features.memory import preferences

    onboard(real)
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]})
    top = recs(real, category="club")["activities"][0]
    assert top["name"] == "CoMit"
    before = preferences.weights("demo-user")["tag:software"]
    assert (
        real.post(f"{API}/activities/{top['activityId']}/feedback", json={"type": "not_interested"}).status_code == 201
    )
    assert preferences.weights("demo-user")["tag:software"] < before
    assert top["activityId"] not in ids(recs(real, category="club"))


def test_reset_preferences_restores_real_club_after_negative_feedback(real):
    from app.features.activity.service import Service
    from app.features.memory import preferences

    onboard(real)
    real.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]})
    first, second = ids(recs(real, category="club"))[:2]
    seeded = preferences.weights("demo-user")
    assert real.post(f"{API}/activities/{first}/feedback", json={"type": "not_interested"}).status_code == 201
    assert real.post(f"{API}/activities/{second}/feedback", json={"type": "participate"}).status_code == 201
    Service().reset_preferences("demo-user")
    available = ids(recs(real, category="club"))
    assert first in available and second not in available
    assert preferences.weights("demo-user") == seeded


def test_real_club_order_differs_by_interest_and_learning_is_user_scoped(real):
    from datetime import date

    def onboard_personalized(dept_user, interest):
        headers = {"X-Dev-User": dept_user}
        assert (
            real.post(
                f"{API}/onboarding/complete",
                headers=headers,
                json={
                    "department": "약학과",
                    "admissionYear": date.today().year,
                    "residence": "dorm",
                    "interests": [interest],
                },
            ).status_code
            == 200
        )
        assert (
            real.put(
                f"{API}/activities/club-divisions", headers=headers, json={"divisions": ["science_tech"]}
            ).status_code
            == 200
        )
        return headers

    def science_cards(headers):
        response = real.get(
            f"{API}/activities/recommendations",
            headers=headers,
            params={"category": "club", "division": "science_tech"},
        )
        assert response.status_code == 200
        return response.json()["activities"]

    developer = onboard_personalized("new-software-club-user", "software")
    researcher = onboard_personalized("new-research-club-user", "research")
    before_developer, before_researcher = science_cards(developer), science_cards(researcher)
    assert before_developer[0]["name"] == "CoMit"
    assert before_researcher[0]["name"] == "HAM"
    ham = next(card for card in before_developer if card["name"] == "HAM")
    response = real.post(
        f"{API}/activities/{ham['activityId']}/feedback", headers=developer, json={"type": "participate"}
    )
    assert response.status_code == 201 and response.json()["preferenceUpdated"]
    after_developer = science_cards(developer)
    assert after_developer[0]["name"] == "HEVEN"  # shares the learned 연구 tag; CoMit no longer leads
    assert science_cards(researcher) == before_researcher
    assert all(
        token not in card["reason"]
        for card in after_developer
        for token in ("research", "software", "조회", "저장", "마감", "인기", "상시 모집")
    )


def test_real_student_council_replaces_mock_rows_and_provides_department_detail(real, monkeypatch):
    from datetime import date

    from app.features.activity import catalog

    cards = recs(real, category="student_council")["activities"]
    assert len(cards) == len({card["activityId"] for card in cards}) == 18
    assert {c["campus"]: sum(row["campus"] == c["campus"] for row in cards) for c in cards} == {
        "humanities": 9,
        "natural": 9,
    }
    assert all(c["recruitStart"] is None and c["recruitEnd"] is None and not c["needsCheck"] for c in cards)
    assert not set(ids({"activities": cards})) & {c["id"] for c in catalog.demo_rows()}
    assert not set(ids({"activities": cards})) & {c.id for c in catalog.candidates(date.today(), "club")}

    response = real.get(f"{API}/activities/30104")
    assert response.status_code == 200
    detail = response.json()
    assert detail["name"] == "문화기획국" and detail["campus"] == "natural"
    assert detail["description"] and detail["applyUrl"] is None
    for term in (
        "제59대 총학생회 S:KNOW",
        "자연과학캠퍼스",
        "주요 담당 업무",
        "https://student.skku.edu/student/index.do",
        "https://www.instagram.com/skku_speak__nsc",
        "현 기수 계정 미확인",
        "council_02.do",
    ):
        assert term in detail["meetingInfo"]

    monkeypatch.setenv("CP_ACTIVITY_MODE", "fake")
    services.reset_cache()
    fake_cards = recs(real, category="student_council")["activities"]
    assert 142 in {c["activityId"] for c in fake_cards}
    assert {c["activityId"] for c in cards}.isdisjoint(c["activityId"] for c in fake_cards)


def test_student_council_personalization_by_campus_and_interest(real):
    from datetime import date

    for user, department, interest in (
        ("new-council-nat", "약학과", "arts_culture"),
        ("new-council-hum", "철학과", "arts_culture"),
        ("new-council-neutral", "약학과", "ai_data"),
    ):
        response = real.post(
            f"{API}/onboarding/complete", headers={"X-Dev-User": user},
            json={"department": department, "admissionYear": date.today().year, "residence": "dorm", "interests": [interest]},
        )  # fmt: skip
        assert response.status_code == 200

    def council(user):
        return real.get(
            f"{API}/activities/recommendations?category=student_council", headers={"X-Dev-User": user}
        ).json()["activities"]

    nat, hum, neutral = map(council, ("new-council-nat", "new-council-hum", "new-council-neutral"))
    assert len(nat) == len(hum) == len(neutral) == 18
    assert nat[0]["activityId"] == 30104 and hum[0]["activityId"] == 30004
    assert neutral[0]["activityId"] == 30101
    assert nat[0]["reason"] == "내 캠퍼스 소속 · 문화예술 선호 반영"
    assert all(term not in card["reason"] for card in nat for term in ("동아리", "모집", "인기", "마감"))


def test_student_council_feedback_and_legacy_history(real):
    from app.features.memory import preferences

    before = preferences.weights("demo-user")
    untagged = real.post(f"{API}/activities/30001/feedback", json={"type": "save"})
    assert untagged.status_code == 201
    assert untagged.json()["preferenceUpdated"] is False and untagged.json()["alertRegistered"] is False
    assert preferences.weights("demo-user") == before
    assert 30001 in [c["activityId"] for c in recs(real, category="student_council")["activities"] if c["isSaved"]]
    assert real.get(f"{API}/activities/30004").status_code == 200
    assert preferences.weights("demo-user")["tag:arts_culture"] > 0
    participate = real.post(f"{API}/activities/30004/feedback", json={"type": "participate"})
    assert participate.status_code == 201 and participate.json()["preferenceUpdated"] is True
    again = real.post(f"{API}/activities/30004/feedback", json={"type": "participate"})
    assert again.status_code == 201 and again.json()["preferenceUpdated"] is False
    dismiss = real.post(f"{API}/activities/30101/feedback", json={"type": "not_interested"})
    assert dismiss.status_code == 201 and dismiss.json()["preferenceUpdated"] is False
    assert {30004, 30101}.isdisjoint(ids(recs(real, category="student_council")))
    db.conn().execute(
        "INSERT INTO feedback(user_id,activity_id,type,at) VALUES(?,?,?,?)", ("demo-user", 142, "save", "2026-12-01")
    )
    db.conn().commit()
    history = real.get(f"{API}/activities/history").json()
    assert {c["activityId"] for c in history["saved"]} == {142, 30001}
    assert {c["activityId"] for c in history["participated"]} == {30004}


@pytest.mark.parametrize("field,value", [("id", 142), ("id", 20001), ("campus", "both"), ("interestTags", ["unknown"])])
def test_invalid_student_council_data_fails_closed(real, monkeypatch, tmp_path, field, value):
    import json

    from app.features.activity import catalog

    data = json.loads(catalog._COUNCILS.read_text(encoding="utf-8"))
    data["departments"][0][field] = value
    path = tmp_path / "invalid-councils.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    catalog._councils.cache_clear()
    monkeypatch.setattr(catalog, "_COUNCILS", path)
    response = real.get(f"{API}/activities/recommendations?category=student_council")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ACTIVITY_CATALOG_UNAVAILABLE"
    assert recs(real, category="external")["activities"]
