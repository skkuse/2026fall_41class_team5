from datetime import date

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
H = {"X-Dev-User": "new-alice"}
YEAR = date.today().year


def body(**kw):
    return {
        "department": "소프트웨어학과", "admissionYear": YEAR - 2, "residence": "commute", "commuteMinutes": 40,
        "hobbies": ["reading"], "interests": ["ai_data"], "goals": ["club"], "goalText": "학회 활동",
    } | kw  # fmt: skip


def fields(r):
    return {f["field"] for f in r.json()["error"]["fields"]}


def test_new_user_not_onboarded_then_complete(real):
    assert real.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is False
    assert real.get(f"{API}/profile", headers=H).status_code == 409
    r = real.post(f"{API}/onboarding/complete", json=body(), headers=H)
    assert r.status_code == 200 and r.json()["studentType"] == "enrolled" and r.json()["admissionYear"] == YEAR - 2
    assert real.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is True
    p = real.get(f"{API}/profile", headers=H).json()
    assert p["department"] == "소프트웨어학과" and p["residence"] == "commute" and p["commuteMinutes"] == 40
    assert p["interests"] == ["ai_data"] and p["hobbies"] == ["reading"] and p["goals"] == ["club"]
    assert p["goalText"] == "학회 활동"


def test_freshman_detected(real):
    r = real.post(f"{API}/onboarding/complete", json=body(admissionYear=YEAR), headers=H)
    assert r.json()["studentType"] == "freshman"


def test_future_year_rejected(real):
    r = real.post(f"{API}/onboarding/complete", json=body(admissionYear=YEAR + 1), headers=H)
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR" and fields(r) == {"admissionYear"}


def test_required_fields(real):
    for missing in ("department", "admissionYear", "residence"):
        b = body()
        del b[missing]
        r = real.post(f"{API}/onboarding/complete", json=b, headers=H)
        assert r.status_code == 400 and missing in fields(r), missing
    assert "interests" in fields(real.post(f"{API}/onboarding/complete", json=body(interests=[]), headers=H))
    assert real.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is False


def test_bounds_and_options(real):
    assert "commuteMinutes" in fields(real.post(f"{API}/onboarding/complete", json=body(commuteMinutes=181), headers=H))
    assert "commuteMinutes" in fields(real.post(f"{API}/onboarding/complete", json=body(commuteMinutes=-1), headers=H))
    assert (
        real.post(f"{API}/onboarding/complete", json=body(commuteMinutes=0, goalText="가" * 100), headers=H).status_code
        == 200
    )
    h2 = {"X-Dev-User": "new-bob"}
    assert "goalText" in fields(real.post(f"{API}/onboarding/complete", json=body(goalText="가" * 101), headers=h2))
    assert "department" in fields(real.post(f"{API}/onboarding/complete", json=body(department="없는학과"), headers=h2))
    assert "interests" in fields(real.post(f"{API}/onboarding/complete", json=body(interests=["nope"]), headers=h2))
    assert "hobbies" in fields(real.post(f"{API}/onboarding/complete", json=body(hobbies=["nope"]), headers=h2))
    assert "goals" in fields(real.post(f"{API}/onboarding/complete", json=body(goals=["nope"]), headers=h2))


def test_dorm_drops_commute_minutes(real):
    real.post(f"{API}/onboarding/complete", json=body(residence="dorm"), headers=H)
    assert real.get(f"{API}/profile", headers=H).json()["commuteMinutes"] is None


def test_double_complete_conflict(real):
    real.post(f"{API}/onboarding/complete", json=body(), headers=H)
    assert real.post(f"{API}/onboarding/complete", json=body(), headers=H).status_code == 409


def test_draft_roundtrip_per_step_and_cleared(real):
    assert real.get(f"{API}/onboarding/draft", headers=H).json()["step"] == 1
    d = {
        "step": 3,
        "answers": {"department": "경영학과", "admissionYear": YEAR - 1, "residence": "dorm", "interests": ["career"]},
    }
    assert real.put(f"{API}/onboarding/draft", json=d, headers=H).json() == {"savedStep": 3}
    got = real.get(f"{API}/onboarding/draft", headers=H).json()
    assert got["step"] == 3 and got["answers"]["department"] == "경영학과" and got["answers"]["interests"] == ["career"]
    assert real.put(f"{API}/onboarding/draft", json={"step": 5, "answers": {}}, headers=H).status_code == 400
    real.post(f"{API}/onboarding/complete", json=body(), headers=H)
    assert real.get(f"{API}/onboarding/draft", headers=H).json()["step"] == 1


def test_profile_update_and_validation(real):
    real.post(f"{API}/onboarding/complete", json=body(), headers=H)
    r = real.put(
        f"{API}/profile",
        json={"residence": "dorm", "interests": ["career", "startup"], "notifyOffsets": ["D-7", "D-1"]},
        headers=H,
    )
    assert r.status_code == 200
    p = real.get(f"{API}/profile", headers=H).json()
    assert (p["residence"], p["interests"], p["notifyOffsets"]) == ("dorm", ["career", "startup"], ["D-7", "D-1"])
    assert p["department"] == "소프트웨어학과" and p["goals"] == ["club"]  # untouched fields kept
    assert p["commuteMinutes"] is None  # dorm clears commute minutes
    assert real.put(f"{API}/profile", json={"notifyOffsets": ["tomorrow"]}, headers=H).status_code == 400
    assert real.put(f"{API}/profile", json={"commuteMinutes": 999}, headers=H).status_code == 400
    assert real.put(f"{API}/profile", json={"interests": []}, headers=H).status_code == 400
    assert "interests" in fields(real.put(f"{API}/profile", json={"interests": ["zzz"]}, headers=H))
    assert real.put(f"{API}/profile", json={"department": "없는학과"}, headers=H).status_code == 400


def test_onboarding_answers_seed_preference_memory(real):
    from app.features.memory import preferences

    real.post(
        f"{API}/onboarding/complete", json=body(interests=["ai_data"], hobbies=["music"], goals=["contest"]), headers=H
    )
    w = preferences.weights("new-alice")
    assert w["tag:ai_data"] > w["tag:music"] > 0 and w["tag:contest"] > 0


def test_interests_change_recommendation_order(real):
    ids = lambda r: [a["activityId"] for a in r.json()["activities"]]  # noqa: E731
    base_user = {"X-Dev-User": "new-base"}
    real.post(f"{API}/onboarding/complete", json=body(interests=["career"], goals=[], hobbies=[]), headers=base_user)
    a = ids(real.get(f"{API}/activities/recommendations?category=extracurricular", headers=base_user))
    real.post(f"{API}/onboarding/complete", json=body(interests=["exchange"], goals=[], hobbies=[]), headers=H)
    b = ids(real.get(f"{API}/activities/recommendations?category=extracurricular", headers=H))
    assert a != b


def test_users_isolated(real):
    real.post(f"{API}/onboarding/complete", json=body(), headers=H)
    assert real.get(f"{API}/users/me", headers={"X-Dev-User": "new-bob"}).json()["onboardingDone"] is False


def test_transcript_methods_delegate(real):
    assert real.get(f"{API}/courses/search?q=자료", headers=H).json()["courses"]
    assert real.get(f"{API}/departments", headers=H).json()["departments"]


@pytest.fixture(params=["fake", "real"])
def profile_client(request, client):
    if request.param == "real":
        return request.getfixturevalue("real")
    return client


def test_official_departments_list(profile_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    response = profile_client.get(f"{API}/departments", headers=H)
    assert response.status_code == 200
    names = response.json()["departments"]
    assert len(names) == len(set(names))
    assert {"철학과", "약학과", "공학계열", "산업인공지능전공", "컴퓨터공학과"} <= set(names)
    assert {"유학동양한국철학과", "성균교양", "자기설계융합전공"}.isdisjoint(names)


def test_catalog_department_onboarding_and_profile_update(profile_client):
    response = profile_client.post(
        f"{API}/onboarding/complete", json=body(department="철학과", admissionYear=YEAR), headers=H
    )
    assert response.status_code == 200
    assert profile_client.get(f"{API}/profile", headers=H).json()["department"] == "철학과"
    response = profile_client.put(f"{API}/profile", json={"department": "약학과"}, headers=H)
    assert response.status_code == 200
    assert profile_client.get(f"{API}/profile", headers=H).json()["department"] == "약학과"


def test_unknown_department_rejected(profile_client):
    invalid = {"department": "없는학과"}
    response = profile_client.put(f"{API}/onboarding/draft", json={"step": 1, "answers": invalid}, headers=H)
    assert response.status_code == 400 and fields(response) == {"department"}
    response = profile_client.post(f"{API}/onboarding/complete", json=body(**invalid), headers=H)
    assert response.status_code == 400 and fields(response) == {"department"}
    assert (
        profile_client.post(f"{API}/onboarding/complete", json=body(admissionYear=YEAR), headers=H).status_code == 200
    )
    response = profile_client.put(f"{API}/profile", json=invalid, headers=H)
    assert response.status_code == 400 and fields(response) == {"department"}
    assert profile_client.get(f"{API}/profile", headers=H).json()["department"] == "소프트웨어학과"


@pytest.mark.parametrize(
    ("department", "campus"),
    [
        ("글로벌융합학부", "humanities"),
        ("약학과", "natural"),
        ("AI융합운영전공", "humanities"),
        ("산업인공지능전공", "natural"),
        ("응용AI융합학부", None),
    ],
)
def test_catalog_department_campus(real, department, campus):
    from app.features.profile.service import campus_of
    from app.shared.profile import profile_store

    response = real.post(f"{API}/onboarding/complete", json=body(department=department, admissionYear=YEAR), headers=H)
    assert response.status_code == 200
    assert campus_of(H["X-Dev-User"]) == campus
    assert profile_store.campus(H["X-Dev-User"]) == campus


def test_all_onboarding_fields_persist_after_reconnect(real, tmp_path):
    import json
    import sqlite3
    from contextlib import closing
    from datetime import datetime

    from app.features.memory import preferences

    answers = body(department="철학과", age=22, gender="female", goalText="  학회 활동  ")
    other = {"X-Dev-User": "new-bob"}
    draft = {"step": 4, "answers": answers}
    assert real.put(f"{API}/onboarding/draft", headers=H, json=draft).status_code == 200

    db.reset()
    services.reset_cache()
    assert real.get(f"{API}/onboarding/draft", headers=H).json() == draft
    assert real.get(f"{API}/onboarding/draft", headers=other).json()["step"] == 1
    result = real.post(f"{API}/onboarding/complete", headers=H, json=answers)
    assert result.status_code == 200

    db.reset()
    services.reset_cache()
    profile = real.get(f"{API}/profile", headers=H).json()
    assert real.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is True
    assert real.get(f"{API}/users/me", headers=other).json()["onboardingDone"] is False
    assert real.get(f"{API}/profile", headers=other).status_code == 409
    assert real.get(f"{API}/onboarding/draft", headers=H).json()["step"] == 1
    expected = answers | {"goalText": "학회 활동", "studentType": "enrolled"}
    columns = {
        "department": "department", "admissionYear": "admission_year", "studentType": "student_type",
        "age": "age", "gender": "gender", "residence": "residence", "commuteMinutes": "commute_minutes",
        "hobbies": "hobbies", "interests": "interests", "goals": "goals", "goalText": "goal_text",
        "updatedAt": "updated_at",
    }  # fmt: skip
    with closing(sqlite3.connect(tmp_path / "cp.db")) as sql:
        sql.row_factory = sqlite3.Row
        row = sql.execute("SELECT * FROM users WHERE user_id=?", (H["X-Dev-User"],)).fetchone()
        assert row["onboarding_done"] == 1 and row["draft"] is None
        datetime.fromisoformat(row["updated_at"])
        stored = {
            key: json.loads(row[column]) if key in {"hobbies", "interests", "goals"} else row[column]
            for key, column in columns.items()
        }
        assert stored == {key: profile[key] for key in columns}
        assert stored == expected | {"updatedAt": profile["updatedAt"]}
        for table in ("pref_weights", "pref_seed"):
            keys = sql.execute(f"SELECT user_id,key FROM {table}").fetchall()  # noqa: S608
            assert {tuple(row) for row in keys} == {
                (H["X-Dev-User"], f"tag:{tag}") for tag in ("reading", "ai_data", "club")
            }
    weights = preferences.weights(H["X-Dev-User"])
    assert weights == {
        "tag:ai_data": preferences.config()["onboarding"]["interests"],
        "tag:reading": preferences.config()["onboarding"]["hobbies"],
        "tag:club": preferences.config()["onboarding"]["goals"],
    }


@pytest.mark.parametrize("failure", ["profile", "preferences"])
def test_onboarding_failure_rolls_back_and_allows_retry(real, monkeypatch, failure):
    from app.features.memory import preferences

    client = TestClient(app, raise_server_exceptions=False)
    draft = {"step": 4, "answers": body()}
    assert real.put(f"{API}/onboarding/draft", headers=H, json=draft).status_code == 200
    with monkeypatch.context() as patch:
        if failure == "profile":
            conn = db.conn()
            conn.execute(
                "CREATE TRIGGER fail_profile BEFORE UPDATE OF onboarding_done ON users "
                "BEGIN SELECT RAISE(ABORT, 'synthetic profile write failure'); END"
            )
            conn.commit()
        else:
            seed = preferences._sync_seeds

            def fail_after_seed(*args, **kwargs):
                seed(*args, **kwargs)
                raise RuntimeError("synthetic preference write failure")

            patch.setattr(preferences, "_sync_seeds", fail_after_seed)
        response = client.post(f"{API}/onboarding/complete", headers=H, json=body())
        assert response.status_code == 500
        if failure == "profile":
            conn.execute("DROP TRIGGER fail_profile")
            conn.commit()

    db.reset()
    services.reset_cache()
    row = (
        db.conn()
        .execute("SELECT onboarding_done, department FROM users WHERE user_id=?", (H["X-Dev-User"],))
        .fetchone()
    )
    assert tuple(row) == (0, None)
    assert real.get(f"{API}/onboarding/draft", headers=H).json() == draft | {
        "answers": draft["answers"] | {"age": None, "gender": None}
    }
    assert preferences.weights(H["X-Dev-User"]) == {}
    assert not db.conn().execute("SELECT 1 FROM pref_seed WHERE user_id=?", (H["X-Dev-User"],)).fetchone()
    assert real.post(f"{API}/onboarding/complete", headers=H, json=body()).status_code == 200


@pytest.mark.parametrize(("mode", "db_path"), [("fake", "unused.sqlite"), ("real", ":memory:")])
def test_nonpersistent_modes_lose_onboarding_on_reset(client, monkeypatch, tmp_path, mode, db_path):
    from app.fakes import state

    monkeypatch.setenv("CP_PROFILE_MODE", mode)
    configured_db = tmp_path / db_path if mode == "fake" else db_path
    monkeypatch.setenv("CP_DB", str(configured_db))
    db.reset()
    try:
        assert client.post(f"{API}/onboarding/complete", headers=H, json=body(admissionYear=YEAR)).status_code == 200
        assert client.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is True
        db.reset()
        state.reset()
        services.reset_cache()
        assert client.get(f"{API}/users/me", headers=H).json()["onboardingDone"] is False
        assert not (tmp_path / db_path).exists()
    finally:
        db.reset()


@pytest.mark.parametrize("failure", ["profile", "preferences"])
def test_profile_edit_rolls_back_and_retries(real, monkeypatch, failure):
    from app.features.memory import preferences

    assert real.post(f"{API}/onboarding/complete", headers=H, json=body()).status_code == 200
    before = real.get(f"{API}/profile", headers=H).json()
    weights = preferences.weights(H["X-Dev-User"])
    edit = {"department": "철학과", "interests": ["exchange"]}
    with monkeypatch.context() as patch:
        if failure == "profile":
            c = db.conn()
            c.execute(
                "CREATE TRIGGER fail_profile_edit BEFORE UPDATE OF department ON users "
                "BEGIN SELECT RAISE(ABORT, 'synthetic edit failure'); END"
            )
            c.commit()
        else:
            seed = preferences._sync_seeds

            def fail_after_seed(*args, **kwargs):
                seed(*args, **kwargs)
                raise RuntimeError("synthetic edit preference failure")

            patch.setattr(preferences, "_sync_seeds", fail_after_seed)
        client = TestClient(app, raise_server_exceptions=False)
        assert client.put(f"{API}/profile", headers=H, json=edit).status_code == 500
        if failure == "profile":
            c.execute("DROP TRIGGER fail_profile_edit")
            c.commit()
    db.reset()
    services.reset_cache()
    assert real.get(f"{API}/profile", headers=H).json() == before
    assert preferences.weights(H["X-Dev-User"]) == weights
    assert real.put(f"{API}/profile", headers=H, json=edit).status_code == 200


def test_profile_edit_persists_and_updates_personalization(real, tmp_path):
    import sqlite3
    from contextlib import closing

    from app.features.memory import preferences
    from app.shared.profile import profile_store

    other = {"X-Dev-User": "new-bob"}
    assert real.post(f"{API}/onboarding/complete", headers=H, json=body(age=22, gender="female")).status_code == 200
    assert real.post(f"{API}/onboarding/complete", headers=other, json=body()).status_code == 200
    other_profile = real.get(f"{API}/profile", headers=other).json()

    def ranking(headers):
        response = real.get(f"{API}/activities/recommendations?category=extracurricular", headers=headers)
        return [item["activityId"] for item in response.json()["activities"]]

    before = ranking(other)
    user_id = H["X-Dev-User"]
    assert preferences.record_event(user_id, 10000, "save", None, ["ai_data"])
    edit = {
        "department": "철학과", "admissionYear": YEAR, "age": None, "gender": None, "residence": "dorm",
        "interests": ["exchange"], "hobbies": ["music"], "goals": ["contest"], "goalText": None,
        "notifyOffsets": ["D-7"],
    }  # fmt: skip
    response = real.put(f"{API}/profile", headers=H, json=edit)
    assert response.status_code == 200
    db.reset()
    services.reset_cache()
    profile = real.get(f"{API}/profile", headers=H).json()
    assert {key: profile[key] for key in edit} == edit
    assert profile["commuteMinutes"] is None and profile["studentType"] == "freshman"
    assert profile["updatedAt"] == response.json()["updatedAt"]
    assert profile_store.campus(user_id) == "humanities"
    with closing(sqlite3.connect(tmp_path / "cp.db")) as conn:
        assert conn.execute("SELECT department, age, goal_text FROM users WHERE user_id=?", (user_id,)).fetchone() == (
            "철학과",
            None,
            None,
        )
    weights = preferences.weights(user_id)
    assert weights["tag:ai_data"] == pytest.approx(preferences.config()["events"]["save"]["tag"])
    assert {"tag:exchange", "tag:music", "tag:contest"} <= weights.keys()
    assert weights["tag:reading"] == weights["tag:club"] == 0
    assert ranking(H) != before and ranking(other) == before
    assert real.get(f"{API}/profile", headers=other).json() == other_profile


def test_edit_validation_and_derived_fields_in_both_modes(profile_client):
    assert profile_client.post(f"{API}/onboarding/complete", headers=H, json=body()).status_code == 200
    invalid_values = {
        "age": 14, "admissionYear": YEAR + 1, "commuteMinutes": 181,
        "goals": ["unknown"], "goalText": "x" * 101, "notifyOffsets": ["tomorrow"],
    }  # fmt: skip
    for key, value in invalid_values.items():
        response = profile_client.put(f"{API}/profile", headers=H, json={key: value})
        assert response.status_code == 400
        assert {field.split(".")[0] for field in fields(response)} == {key}
    assert (
        profile_client.put(f"{API}/profile", headers=H, json={"admissionYear": YEAR, "residence": "dorm"}).status_code
        == 200
    )
    saved = profile_client.get(f"{API}/profile", headers=H).json()
    assert (saved["studentType"], saved["residence"], saved["commuteMinutes"]) == ("freshman", "dorm", None)
