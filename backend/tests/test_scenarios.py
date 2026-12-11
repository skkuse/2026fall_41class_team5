"""Scenarios A-D from the plan, end to end against the Fakes."""

from conftest import API, sse

NEW = {"X-Dev-User": "new-student"}


def test_scenario_a_onboarding_home_guide(client):
    assert client.get(f"{API}/briefings/today", headers=NEW).status_code == 409
    done = client.post(
        f"{API}/onboarding/complete",
        headers=NEW,
        json={
            "department": "소프트웨어학과",
            "admissionYear": 2026,
            "residence": "commute",
            "commuteMinutes": 40,
            "interests": ["ai_data"],
        },
    )
    assert done.status_code == 200 and done.json()["studentType"] == "freshman"
    today = client.get(f"{API}/briefings/today", headers=NEW).json()
    assert 0 < len(today["briefings"]) <= 10
    item = client.put(
        f"{API}/guide/checklist/7", headers=NEW, json={"done": True, "changedAt": "2026-12-02T10:00:00+09:00"}
    )
    assert item.json()["applied"] is True
    assert next(i for i in client.get(f"{API}/guide/checklist", headers=NEW).json()["items"] if i["itemId"] == 7)[
        "done"
    ]


def test_scenario_b_chat_answer_then_pin_deadline(client):
    events = sse(client, "장학금 신청은 어떻게 해?")
    names = [e for e, _ in events]
    assert names[0] == "status" and names[-1] == "done" and "delta" in names
    done = events[-1][1]
    assert done["status"] == "answered" and done["sources"] and done["deadline"]
    pin = client.post(f"{API}/chat/messages/{done['chatId']}/pin")
    assert pin.status_code == 201
    top = client.get(f"{API}/briefings/today").json()["briefings"][0]
    assert top["briefingId"] == pin.json()["briefingId"] and top["isPinned"]


def test_chat_states_held_reset_error_and_prestream(client):
    assert sse(client, "보류 테스트")[-1][1]["department"]["name"]
    assert "reset" in [e for e, _ in sse(client, "리셋 테스트")]
    assert sse(client, "오류 테스트")[-1][0] == "error"
    assert sse(client, "날씨 어때")[-1][1]["status"] == "out_of_scope"
    r = client.post(f"{API}/chat/messages", json={"sessionId": "s", "question": "503 테스트"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "LLM_UNAVAILABLE"


def test_chat_timeout_emits_error_event(client, monkeypatch):
    from app.routers import chat

    monkeypatch.setattr(chat, "TIMEOUT_SECONDS", 0.4)
    assert sse(client, "느림 테스트")[-1] == (
        "error",
        {"code": "TIMEOUT", "message": "답변 시간이 너무 오래 걸려요. 다시 시도해 주세요.", "retryable": True},
    )


def test_scenario_c_activities_feedback_changes_order(client):
    first = client.get(f"{API}/activities/recommendations").json()
    assert first["needsClubDivisions"] is True and all(a["category"] != "club" for a in first["activities"])
    client.put(f"{API}/activities/club-divisions", json={"divisions": ["science_tech"]})
    recs = client.get(f"{API}/activities/recommendations").json()
    assert recs["needsClubDivisions"] is False and recs["activities"][0]["division"] == "science_tech"
    top = recs["activities"][0]["activityId"]
    assert client.post(f"{API}/activities/{top}/feedback", json={"type": "not_interested"}).status_code == 201
    after = client.get(f"{API}/activities/recommendations").json()
    assert top not in [a["activityId"] for a in after["activities"]]


def test_scenario_d_timetable_generate_save(client):
    body = {"semester": "2027-1", "request": "AI 수업 듣고 싶고, 금요일은 공강", "residence": "commute"}
    res = client.post(f"{API}/timetables/generate", json=body).json()
    assert res["status"] == "ok" and 1 <= len(res["plans"]) <= 3 and "FRI" in res["parsedConditions"]["freeDays"]
    tid = res["plans"][0]["timetableId"]
    assert client.post(f"{API}/timetables/{tid}/save", json={}).status_code == 200
    assert client.post(f"{API}/timetables/{tid}/save", json={}).json()["error"]["code"] == "SAVED_TIMETABLE_EXISTS"
    assert client.post(f"{API}/timetables/{tid}/save", json={"mode": "append"}).status_code == 200
    assert len(client.get(f"{API}/timetables/saved").json()["timetables"]) == 2


def test_timetable_infeasible_and_missing_residence(client):
    r = client.post(
        f"{API}/timetables/generate",
        json={
            "semester": "2027-1",
            "residence": "dorm",
            "conditions": {"freeDays": ["MON", "TUE", "WED", "THU", "FRI"]},
        },
    ).json()
    assert r["status"] == "infeasible" and r["failure"]["suggestions"][0]["change"]
    # residence given once is stored in the profile (SDD 6.13); a fresh user without it must be rejected
    fresh = client.post(f"{API}/timetables/generate", json={"semester": "2027-1"}, headers={"X-Dev-User": "fresh-user"})
    assert fresh.status_code == 400 and fresh.json()["error"]["fields"][0]["field"] == "residence"


def test_users_are_isolated(client):
    client.put(f"{API}/briefings/5501/pin", json={"pinned": True}, headers={"X-Dev-User": "alice"})
    bob = client.get(f"{API}/briefings/today", headers={"X-Dev-User": "bob"}).json()["briefings"]
    assert not any(b["isPinned"] for b in bob)


def test_sse_done_always_carries_every_contract_key(client):
    """Nullable fields must be sent as null (not omitted) so generated TS types stay truthful."""
    done = sse(client, "수강신청 어떻게 해?")[-1][1]
    assert set(done) == {"chatId", "status", "sources", "department", "deadline", "deadlineNoticeId"}
    assert done["department"] is None and done["deadline"] is None
