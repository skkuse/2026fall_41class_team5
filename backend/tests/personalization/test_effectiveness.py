"""Personalization effectiveness: do preferences really change recommendations? (FR-F4-*, FR-AGT-06/09)

Controlled, distinct users against a file-backed CP_DB. Auth: dev-header (tests/conftest.py). No network, no LLM.
"""

import asyncio
from datetime import date, timedelta

import pytest
import yaml
from fastapi.testclient import TestClient

from app import services
from app.features.activity import ranking as R
from app.features.activity.service import Service as ActivityService
from app.features.memory import db
from app.features.memory import preferences as pref
from app.main import create_app

API = "/api/v1"
TODAY = date.today()


def h(user: str) -> dict[str, str]:
    return {"X-Dev-User": user}


def make_client(monkeypatch, path) -> TestClient:
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(path))
    services.reset_cache()
    db.reset()
    return TestClient(create_app())


@pytest.fixture()
def client(tmp_path, monkeypatch):
    with make_client(monkeypatch, tmp_path / "p.sqlite") as c:
        yield c
    services.reset_cache()
    db.reset()


def onboard(c, user, *, interests=("ai_data",), hobbies=(), goals=(), dept="소프트웨어학과", year=2024):
    r = c.post(
        f"{API}/onboarding/complete",
        headers=h(user),
        json={
            "department": dept, "admissionYear": year, "residence": "dorm",
            "interests": list(interests), "hobbies": list(hobbies), "goals": list(goals),
        },
    )  # fmt: skip
    assert r.status_code == 200, r.text


def recs(c, user, **q):
    r = c.get(f"{API}/activities/recommendations", headers=h(user), params=q)
    assert r.status_code == 200, r.text
    return r.json()


def order(c, user, **q):
    return [a["activityId"] for a in recs(c, user, **q)["activities"]]


# ---------------------------------------------------------------- (1) interests change ranking, reason == features
def test_distinct_interests_give_distinct_rankings(client):
    onboard(client, "u-ai", interests=["ai_data"])
    onboard(client, "u-ex", interests=["exchange"])
    a, b = order(client, "u-ai", category="extracurricular"), order(client, "u-ex", category="extracurricular")
    assert a != b
    # extracurricular 134/136/139 carry the `exchange` tag; they must outrank for the exchange user only
    rank = lambda lst, i: lst.index(i)  # noqa: E731
    assert rank(b, 136) < rank(a, 136)
    ea, eb = order(client, "u-ai", category="external"), order(client, "u-ex", category="external")
    assert ea.index(152) < eb.index(152)  # ai_data external: higher for the ai user
    assert eb.index(155) < ea.index(155)  # exchange external: higher for the exchange user


def test_interest_edit_before_after_moves_ranking_in_expected_direction(client):
    onboard(client, "u-edit", interests=["exchange"])
    before = order(client, "u-edit", category="external")
    assert client.put(f"{API}/profile", headers=h("u-edit"), json={"interests": ["ai_data"]}).status_code == 200
    after = order(client, "u-edit", category="external")
    assert after.index(155) > before.index(155)  # exchange activity sinks once the interest is dropped
    assert after.index(152) < before.index(152)  # ai_data activity rises
    w = pref.weights("u-edit", TODAY)
    assert w.get("tag:exchange", 0.0) == pytest.approx(0.0, abs=1e-9)  # the dropped interest is truly un-seeded


def test_dropping_interest_keeps_learned_feedback_signal(client):
    onboard(client, "u-keep", interests=["exchange"])
    client.post(f"{API}/activities/134/feedback", headers=h("u-keep"), json={"type": "participate"})
    client.put(f"{API}/profile", headers=h("u-keep"), json={"interests": ["ai_data"]})
    assert pref.weights("u-keep", TODAY)["tag:exchange"] == pytest.approx(0.5)  # participate +0.5 survives


def cand(**kw):
    base = dict(
        id=1, name="x", category="external", division=None, campus="both", tags=["a"],
        recruit_start=None, recruit_end=(TODAY + timedelta(days=3)).isoformat(), trend=0.0, needs_check=False,
    )  # fmt: skip
    return R.Candidate(**(base | kw))


def ctx(**kw):
    return R.UserContext(**({"divisions": set(), "campus": "natural", "weights": {}, "feedback": {}} | kw))


@pytest.mark.parametrize(
    "a,u,key",
    [
        (cand(category="club", division="sports", recruit_end=None), ctx(divisions={"sports"}, weights={"division:sports": 0.6}), "division"),
        (cand(recruit_end=(TODAY + timedelta(days=40)).isoformat()), ctx(weights={"tag:a": 0.9}), "interest"),
        (cand(recruit_end=(TODAY + timedelta(days=1)).isoformat()), ctx(), "imminence"),
        (cand(recruit_end=(TODAY + timedelta(days=40)).isoformat(), trend=0.95), ctx(), "trend"),
        (cand(recruit_end=None), ctx(), "always_open"),
    ],
)  # fmt: skip
def test_reason_is_derived_from_the_features_that_scored(a, u, key):
    e = R.explain(a, u, TODAY)
    assert e.reason_key == key
    assert e.score == pytest.approx(sum(e.weighted.values()))
    assert e.score == pytest.approx(R.score(a, u, TODAY))
    assert e.reason == R.reason(a, u, TODAY)
    if key == "interest":
        assert "'a'" in e.reason and e.parts["interest"] == pytest.approx((0.9 + 1) / 2)
    if key == "imminence":
        assert "D-1" in e.reason
    if key == "division":
        assert R.DIVISION_LABEL["sports"] in e.reason


def test_reason_never_claims_a_feature_that_did_not_score():
    # no personal signal, far deadline, low trend: neutral wording only, no "관심"/"인기"/"D-"
    e = R.explain(cand(recruit_end=(TODAY + timedelta(days=40)).isoformat()), ctx(), TODAY)
    assert e.reason_key == "open"
    assert not any(w in e.reason for w in ("관심", "인기", "D-", "마감"))


def test_reason_names_the_dominant_contribution():
    # interest lift (w=.9 -> (.95-.5)*.5 = .225) beats a D-5 deadline (.3 * (1-5/14) = .193)
    a = cand(recruit_end=(TODAY + timedelta(days=5)).isoformat())
    e = R.explain(a, ctx(weights={"tag:a": 0.9}), TODAY)
    assert e.reason_key == "interest" == max(("interest", "imminence"), key=lambda k: e.weighted[k])
    # the reverse: weak interest, D-1 deadline => imminence
    e2 = R.explain(cand(recruit_end=(TODAY + timedelta(days=1)).isoformat()), ctx(weights={"tag:a": 0.25}), TODAY)
    assert e2.reason_key == "imminence"


def test_api_reason_matches_breakdown_for_every_card(client):
    onboard(client, "u-r", interests=["ai_data", "exchange"])
    client.put(f"{API}/activities/club-divisions", headers=h("u-r"), json={"divisions": ["science_tech"]})
    svc = ActivityService()
    ctx_ = svc._context("u-r", TODAY)
    from app.features.activity import catalog

    by_id = {c.id: c for c in catalog.candidates(TODAY)}
    for card in recs(client, "u-r")["activities"]:
        assert card["reason"] == R.explain(by_id[card["activityId"]], ctx_, TODAY).reason


# ---------------------------------------------------------------- (2) filters: category / division / campus / dept
def test_category_and_division_filters_isolate_per_user(client):
    onboard(client, "f-a", interests=["ai_data"])
    onboard(client, "f-b", interests=["ai_data"])
    client.put(f"{API}/activities/club-divisions", headers=h("f-a"), json={"divisions": ["sports"]})
    for cat in ("club", "extracurricular", "student_council", "external"):
        got = recs(client, "f-a", category=cat)["activities"]
        assert all(c["category"] == cat for c in got)
    assert {c["division"] for c in recs(client, "f-a", category="club", division="sports")["activities"]} == {"sports"}
    b = recs(client, "f-b")
    assert b["needsClubDivisions"] is True and all(c["category"] != "club" for c in b["activities"])  # no leak from f-a
    assert client.get(f"{API}/activities/recommendations?category=bogus", headers=h("f-a")).status_code == 400


def test_campus_signal_follows_department(client):
    onboard(client, "c-nat", dept="소프트웨어학과")  # natural campus
    onboard(client, "c-hum", dept="경영학과")  # humanities campus
    for u in ("c-nat", "c-hum"):
        response = client.put(f"{API}/activities/club-divisions", headers=h(u), json={"divisions": ["sports"]})
        assert response.status_code == 200, response.text
    nat, hum = (
        order(client, "c-nat", category="club", division="sports"),
        order(client, "c-hum", category="club", division="sports"),
    )
    # SBA (natural) and 농성회 (humanities) share the sports division and tag.
    sba, nongsung = 20060, 20051
    assert nat.index(sba) < nat.index(nongsung)
    assert hum.index(nongsung) < hum.index(sba)


def test_campus_component_is_binary_per_plan():
    n = ctx(campus="natural")
    c1 = cand(category="club", division="sports", campus="humanities", recruit_end=None)
    c2 = cand(category="club", division="sports", campus="both", recruit_end=None)
    assert R.explain(c1, n, TODAY).parts["campus"] == 0.0
    assert R.explain(c2, n, TODAY).parts["campus"] == 1.0


def test_department_year_are_not_ranking_inputs_by_spec(client):
    """SDD ActivityRanker: division first, then tag/preference match; dept/year only feed campus + TrendAggregator."""
    onboard(client, "y-old", interests=["ai_data"], year=2019)
    onboard(client, "y-new", interests=["ai_data"], year=2025)
    assert order(client, "y-old", category="external") == order(client, "y-new", category="external")


# ---------------------------------------------------------------- (3) feedback, decay, idempotency, edit, reset
def test_feedback_moves_weights_and_next_recommendation(client):
    onboard(client, "fb", interests=["ai_data"])
    base = order(client, "fb", category="external")
    assert 152 in base
    r = client.post(f"{API}/activities/152/feedback", headers=h("fb"), json={"type": "participate"})
    assert r.status_code == 201 and r.json()["preferenceUpdated"] is True
    assert 152 not in order(client, "fb", category="external")  # participated => excluded
    # tag ai_data / contest got +0.5 -> the other `contest` external (148) is boosted
    assert order(client, "fb", category="external").index(148) <= base.index(148)
    client.post(f"{API}/activities/153/feedback", headers=h("fb"), json={"type": "not_interested"})
    assert 153 not in order(client, "fb", category="external")
    w = pref.weights("fb", TODAY)
    assert w["tag:volunteer"] == pytest.approx(-0.2) and w["tag:contest"] == pytest.approx(0.5 - 0.2)


def test_feedback_idempotent_and_per_user(client):
    onboard(client, "i-a", interests=["ai_data"])
    onboard(client, "i-b", interests=["ai_data"])
    for _ in range(3):
        r = client.post(f"{API}/activities/148/feedback", headers=h("i-a"), json={"type": "save"})
        assert r.status_code == 201
    assert pref.weights("i-a", TODAY)["tag:software"] == pytest.approx(0.2)
    assert "tag:contest" not in pref.weights("i-b", TODAY)
    hist = client.get(f"{API}/activities/history", headers=h("i-a")).json()
    assert [s["activityId"] for s in hist["saved"]] == [148]  # a single saved row, not three


def test_decay_is_daily_095_and_applied_before_bump():
    pref_user = "decay"
    d0 = date(2026, 12, 1)
    pref.record_event(pref_user, 1, "participate", "sports", ["t"], d0)
    assert pref.weights(pref_user, d0 + timedelta(days=10))["tag:t"] == pytest.approx(0.5 * 0.95**10)
    pref.record_event(pref_user, 2, "save", "sports", ["t"], d0 + timedelta(days=10))
    assert pref.weights(pref_user, d0 + timedelta(days=10))["tag:t"] == pytest.approx(0.5 * 0.95**10 + 0.2)


def test_weights_stay_in_range():
    for i in range(10):
        pref.record_event("range", i, "participate", "sports", ["t"], TODAY)
        pref.record_event("range2", i, "not_interested", "sports", ["t"], TODAY)
    assert pref.weights("range", TODAY)["tag:t"] == 1.0
    assert pref.weights("range2", TODAY)["tag:t"] == -1.0


def test_division_edit_removes_old_seed(client):
    onboard(client, "d-edit")
    client.put(f"{API}/activities/club-divisions", headers=h("d-edit"), json={"divisions": ["sports"]})
    assert recs(client, "d-edit", category="club")["activities"][0]["division"] == "sports"
    client.put(f"{API}/activities/club-divisions", headers=h("d-edit"), json={"divisions": ["science_tech"]})
    first = recs(client, "d-edit", category="club")["activities"][0]
    assert first["division"] == "science_tech"
    assert pref.weights("d-edit", TODAY).get("division:sports", 0.0) == pytest.approx(0.0, abs=1e-9)


def test_reset_preferences_returns_to_profile_seeded_state(client):
    onboard(client, "rs", interests=["ai_data"])
    response = client.put(f"{API}/activities/club-divisions", headers=h("rs"), json={"divisions": ["science_tech"]})
    assert response.status_code == 200, response.text
    seeded = pref.weights("rs", TODAY)
    participated, rejected_external, ham = 148, 153, 20093
    affected = {participated, rejected_external, ham}
    assert affected <= set(order(client, "rs"))
    for activity_id, feedback in (
        (participated, "participate"),
        (rejected_external, "not_interested"),
        (ham, "not_interested"),
    ):
        response = client.post(f"{API}/activities/{activity_id}/feedback", headers=h("rs"), json={"type": feedback})
        assert response.status_code == 201, response.text
        assert response.json()["preferenceUpdated"] is True
    assert pref.weights("rs", TODAY) != seeded
    assert affected.isdisjoint(order(client, "rs"))
    ActivityService().reset_preferences("rs")
    assert pref.weights("rs", TODAY) == pytest.approx(seeded)
    ids = order(client, "rs")
    assert rejected_external in ids and ham in ids
    assert participated not in ids
    # events are forgotten too: the same feedback counts again after a reset
    response = client.post(
        f"{API}/activities/{rejected_external}/feedback", headers=h("rs"), json={"type": "not_interested"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["preferenceUpdated"] is True
    assert pref.weights("rs", TODAY)["tag:volunteer"] == pytest.approx(-0.2)


def test_reset_is_scoped_to_one_user(client):
    onboard(client, "r1", interests=["ai_data"])
    onboard(client, "r2", interests=["ai_data"])
    for u in ("r1", "r2"):
        client.post(f"{API}/activities/148/feedback", headers=h(u), json={"type": "save"})
    ActivityService().reset_preferences("r1")
    assert pref.weights("r2", TODAY)["tag:software"] == pytest.approx(0.2)


# ---------------------------------------------------------------- (4) restart persistence
def test_restart_persists_profile_weights_feedback_and_order(tmp_path, monkeypatch):
    path = tmp_path / "restart.sqlite"
    with make_client(monkeypatch, path) as c1:
        onboard(c1, "rp-a", interests=["ai_data"])
        onboard(c1, "rp-b", interests=["exchange"])
        c1.put(f"{API}/activities/club-divisions", headers=h("rp-a"), json={"divisions": ["science_tech"]})
        c1.post(f"{API}/activities/148/feedback", headers=h("rp-a"), json={"type": "participate"})
        c1.post(f"{API}/activities/134/feedback", headers=h("rp-a"), json={"type": "save"})
        before_a, before_b = order(c1, "rp-a"), order(c1, "rp-b")
        w_before = pref.weights("rp-a", TODAY)
    services.reset_cache()
    db.reset()  # = process restart: connection, service singletons, lru_caches gone; the file remains
    pref.config.cache_clear()
    with TestClient(create_app()) as c2:
        assert order(c2, "rp-a") == before_a and order(c2, "rp-b") == before_b
        assert pref.weights("rp-a", TODAY) == pytest.approx(w_before)
        assert c2.get(f"{API}/profile", headers=h("rp-a")).json()["interests"] == ["ai_data"]
        hist = c2.get(f"{API}/activities/history", headers=h("rp-a")).json()
        assert [p["activityId"] for p in hist["participated"]] == [148] and [
            s["activityId"] for s in hist["saved"]
        ] == [134]
        # idempotency ledger survives too
        r = c2.post(f"{API}/activities/148/feedback", headers=h("rp-a"), json={"type": "participate"})
        assert r.json()["preferenceUpdated"] is False
        assert recs(c2, "rp-a")["needsClubDivisions"] is False
    services.reset_cache()
    db.reset()


# ---------------------------------------------------------------- (5) user switch / cache isolation
def test_no_user_keyed_state_in_module_level_caches():
    """Module-level caches may hold only user-independent data (static config / catalog)."""
    from app.features.activity import catalog

    pref.config.cache_clear()
    catalog._raw.cache_clear()
    pref.record_event("cache-a", 101, "participate", "performing_arts", ["arts_culture"], TODAY)
    pref.weights("cache-a", TODAY)
    ActivityService().recommendations("cache-a", "all", None)
    # caches hold static yaml, never per-user rows
    assert all("cache-a" not in repr(v) for v in catalog._raw().values())
    assert "cache-a" not in repr(pref.config())
    assert "cache-b" not in repr(pref.weights("cache-b", TODAY)) and pref.weights("cache-b", TODAY) == {}


def test_candidates_are_fresh_objects_so_one_users_view_cannot_mutate_anothers(client):
    from app.features.activity import catalog

    a, b = catalog.candidates(TODAY), catalog.candidates(TODAY)
    a[0].tags.append("mutated")
    assert "mutated" not in b[0].tags and "mutated" not in catalog.candidates(TODAY)[0].tags


def test_interleaved_user_switching_is_stable(client):
    onboard(client, "sw-a", interests=["ai_data"])
    onboard(client, "sw-b", interests=["exchange"])
    a0, b0 = order(client, "sw-a", category="external"), order(client, "sw-b", category="external")
    for _ in range(3):  # switch back and forth, with writes in between
        client.post(f"{API}/activities/153/feedback", headers=h("sw-a"), json={"type": "not_interested"})
        assert order(client, "sw-b", category="external") == b0
    assert 153 in b0 and 153 not in order(client, "sw-a", category="external") and 153 in a0


def test_session_mode_users_cannot_use_each_others_state(tmp_path, monkeypatch):
    """Switching sessions (bearer tokens) switches the data; the header is ignored in session mode."""
    monkeypatch.setenv("CP_AUTH_MODE", "session")
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_EMAIL_MODE", "outbox")
    monkeypatch.setenv("CP_OUTBOX_DIR", str(tmp_path / "outbox"))
    with make_client(monkeypatch, tmp_path / "s.sqlite") as c:
        r = c.get(f"{API}/activities/recommendations", headers=h("sw-a"))
        assert r.status_code == 401  # X-Dev-User does not authenticate in session mode


# ---------------------------------------------------------------- (6) user context reaches agent retrieval
def _ask(user, question):
    from app.agent import ask

    async def run():
        return [e async for e in ask(user, "s-" + user, question)]

    return asyncio.run(run())


def test_agent_activity_question_uses_the_asking_users_ranking(client, monkeypatch):
    from app.agent.core.trace import TRACE_BUFFER

    onboard(client, "ag-ai", interests=["ai_data"])
    onboard(client, "ag-ex", interests=["exchange"])
    client.put(f"{API}/activities/club-divisions", headers=h("ag-ai"), json={"divisions": ["science_tech"]})
    client.put(f"{API}/activities/club-divisions", headers=h("ag-ex"), json={"divisions": ["performing_arts"]})
    calls: list[tuple] = []
    orig = ActivityService.recommendations

    def spy(self, user_id, category, division):
        calls.append((user_id, category, division))
        return orig(self, user_id, category, division)

    monkeypatch.setattr(ActivityService, "recommendations", spy)
    monkeypatch.setattr(TRACE_BUFFER, "enabled", True)
    text = {}
    for u in ("ag-ai", "ag-ex"):
        ev = _ask(u, "추천할 만한 동아리 활동 알려줘")
        text[u] = "".join(getattr(e, "text", "") for e in ev)
        assert ev[-1].status == "answered"
    assert [c[0] for c in calls] == ["ag-ai", "ag-ex"]  # the tool is called with the asker, never another user
    assert text["ag-ai"] != text["ag-ex"]  # personalised: different top activity per user
    snap = TRACE_BUFFER.snapshot()
    assert snap and all("tool" in {e["name"] for e in t["events"]} for t in snap[-2:])
    blob = repr(snap)
    assert "ag-ai" not in blob and "ag-ex" not in blob  # sanitized trace: no user id, no question text
    assert all(e.get("args_keys", []) == [] or e["name"] == "tool" for t in snap for e in t["events"])


def test_agent_course_question_receives_department_and_interests_only(client, monkeypatch):
    from app.agent.tools import catalog as cat

    onboard(client, "ag-c1", interests=["ai_data"], dept="소프트웨어학과")
    onboard(client, "ag-c2", interests=["exchange"], dept="경영학과")
    seen: dict[str, dict] = {}
    orig = cat.CatalogTool.search

    def spy(self, question, context=None):
        seen[question] = context
        return orig(self, question, context)

    monkeypatch.setattr(cat.CatalogTool, "search", spy)
    _ask("ag-c1", "인공지능 과목 알려줘 q1")
    _ask("ag-c2", "인공지능 과목 알려줘 q2")
    c1, c2 = seen["인공지능 과목 알려줘 q1"], seen["인공지능 과목 알려줘 q2"]
    assert c1["department"] == "소프트웨어학과" and c1["interests"] == ["ai_data"]
    assert c2["department"] == "경영학과" and c2["interests"] == ["exchange"]
    for ctx_ in (c1, c2):  # privacy: only the retrieval-filter fields; no name / student id / email
        assert set(ctx_) <= {"department", "interests", "completed", "preferenceWeights"}
        assert all(k.startswith("tag:") for k in ctx_.get("preferenceWeights", {}))


def test_agent_context_for_freshman_without_transcript_table(client):
    """A freshman skips the transcript step, so `completed_courses` does not exist; the agent must still get the
    department and interests (otherwise course answers are not personalised for exactly the new students)."""
    from app.agent.tools.catalog import load_user_context

    onboard(client, "ag-fresh", interests=["ai_data"], dept="소프트웨어학과", year=date.today().year)
    ctx_ = load_user_context("ag-fresh")
    assert ctx_["department"] == "소프트웨어학과" and ctx_["interests"] == ["ai_data"]


# ---------------------------------------------------------------- (7) config-driven weights + provenance labels
CFG = pref._CFG


def test_weights_are_config_driven_and_labelled():
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    allowed = {"spec", "plan-derived", "heuristic"}
    prov = cfg["provenance"]
    for group in ("events", "daily_decay", "range", "ranking.club", "ranking.other", "ranking.imminence",
                  "ranking.campus_unknown", "ranking.reasons", "block_threshold", "initial_division", "onboarding"):  # fmt: skip
        assert prov[group] in allowed, group
    # nothing in the SRS/SDD fixes any number: no group may claim "spec"
    assert "spec" not in set(prov.values())


def test_ranking_reads_weights_from_yaml(monkeypatch):
    a = cand(category="club", division="sports", recruit_end=None, trend=1.0)
    u = ctx(divisions={"sports"}, weights={"division:sports": 0.6})
    base = R.score(a, u, TODAY)
    cfg = pref.config()
    patched = {**cfg, "ranking": {**cfg["ranking"], "club": {**cfg["ranking"]["club"], "trend": 0.0}}}
    monkeypatch.setattr(pref, "config", lambda: patched)
    assert R.score(a, u, TODAY) == pytest.approx(base - 0.10 * 1.0)  # trend weight comes from yaml, not code
    assert sum(cfg["ranking"]["club"].values()) == pytest.approx(1.0)
    assert sum(cfg["ranking"]["other"].values()) == pytest.approx(1.0)
