"""DG-2 MOCK admin (SDD 6.15, FR-ADM-01..07). Seeded data, no crawling, admin = demo-admin only."""

import pytest

API = "/api/v1"
ADMIN = {"X-Dev-User": "demo-admin"}


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/admin/crawl-targets", None),
        (
            "POST",
            "/admin/crawl-targets",
            {"name": "n", "url": "https://x.example/a", "type": "notice_board", "interval": "6h"},
        ),
        ("DELETE", "/admin/crawl-targets/1", None),
        ("POST", "/admin/crawl-runs", {"targetId": 1}),
        ("GET", "/admin/review-cases", None),
        ("PUT", "/admin/review-cases/41", {"result": "no_issue"}),
        ("GET", "/admin/activities", None),
        ("DELETE", "/admin/activities/1", None),
        ("GET", "/admin/graduation-rules?department=소프트웨어학과&admissionYear=2027", None),
    ],
)
def test_non_admin_gets_403(client, method, path, body):
    r = client.request(method, API + path, json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"


def test_crawl_targets_seeded_add_delete(client):
    got = client.get(f"{API}/admin/crawl-targets", headers=ADMIN).json()
    assert got["mock"] is True and len(got["targets"]) >= 2
    created = client.post(
        f"{API}/admin/crawl-targets",
        headers=ADMIN,
        json={"name": "장학 공지", "url": "https://www.skku.edu/scholar", "type": "notice_board", "interval": "6h"},
    )
    assert created.status_code == 201
    tid = created.json()["targetId"]
    assert tid in [t["targetId"] for t in client.get(f"{API}/admin/crawl-targets", headers=ADMIN).json()["targets"]]
    assert client.delete(f"{API}/admin/crawl-targets/{tid}", headers=ADMIN).status_code == 204
    assert client.delete(f"{API}/admin/crawl-targets/{tid}", headers=ADMIN).status_code == 404


def test_crawl_target_url_must_be_http(client):
    r = client.post(
        f"{API}/admin/crawl-targets",
        headers=ADMIN,
        json={"name": "x", "url": "javascript:alert(1)", "type": "notice_board", "interval": "6h"},
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_crawl_run_is_a_mock_that_records_last_run(client):
    t = client.get(f"{API}/admin/crawl-targets", headers=ADMIN).json()["targets"][0]
    r = client.post(f"{API}/admin/crawl-runs", headers=ADMIN, json={"targetId": t["targetId"]})
    assert r.status_code == 202 and r.json()["runId"] >= 1
    after = client.get(f"{API}/admin/crawl-targets", headers=ADMIN).json()["targets"][0]
    assert after["lastStatus"] == "success" and after["lastRunAt"]
    assert client.post(f"{API}/admin/crawl-runs", headers=ADMIN, json={"targetId": 9999}).status_code == 404


def test_review_cases_list_filter_and_save(client):
    pending = client.get(f"{API}/admin/review-cases?status=pending", headers=ADMIN).json()["cases"]
    assert pending and all(c["status"] == "pending" for c in pending)
    cid = pending[0]["caseId"]
    r = client.put(
        f"{API}/admin/review-cases/{cid}",
        headers=ADMIN,
        json={"result": "add_knowledge", "note": "출처 부족", "addedSources": ["https://www.skku.edu/notice/1"]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "done" and body["reindexRunId"] >= 1
    done = client.get(f"{API}/admin/review-cases?status=done", headers=ADMIN).json()["cases"]
    assert cid in [c["caseId"] for c in done]


def test_review_without_sources_has_null_reindex_and_unreachable_is_422(client):
    cases = client.get(f"{API}/admin/review-cases?status=pending", headers=ADMIN).json()["cases"]
    r = client.put(f"{API}/admin/review-cases/{cases[0]['caseId']}", headers=ADMIN, json={"result": "no_issue"})
    assert r.status_code == 200 and r.json()["reindexRunId"] is None
    bad = client.put(
        f"{API}/admin/review-cases/{cases[1]['caseId']}",
        headers=ADMIN,
        json={"result": "add_knowledge", "addedSources": ["http://dead.invalid/x"]},
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "SOURCE_UNREACHABLE"
    assert bad.json()["error"]["fields"][0]["field"] == "addedSources.0"
    assert client.put(f"{API}/admin/review-cases/999", headers=ADMIN, json={"result": "no_issue"}).status_code == 404


def test_activities_crud(client):
    seeded = client.get(f"{API}/admin/activities", headers=ADMIN).json()
    assert seeded["mock"] is True and seeded["activities"]
    c = client.post(
        f"{API}/admin/activities",
        headers=ADMIN,
        json={
            "name": "교내 해커톤",
            "category": "external",
            "description": "48시간",
            "tags": ["개발"],
            "recruitEnd": "2027-04-01",
        },
    )
    assert c.status_code == 201
    aid = c.json()["activityId"]
    u = client.put(f"{API}/admin/activities/{aid}", headers=ADMIN, json={"recruitEnd": "2027-04-05"})
    assert u.status_code == 200 and u.json()["activityId"] == aid
    items = {a["activityId"]: a for a in client.get(f"{API}/admin/activities", headers=ADMIN).json()["activities"]}
    assert items[aid]["recruitEnd"] == "2027-04-05" and items[aid]["name"] == "교내 해커톤"
    assert client.delete(f"{API}/admin/activities/{aid}", headers=ADMIN).status_code == 204
    assert client.put(f"{API}/admin/activities/{aid}", headers=ADMIN, json={"name": "x"}).status_code == 404


def test_club_activity_requires_division(client):
    r = client.post(
        f"{API}/admin/activities", headers=ADMIN, json={"name": "동아리", "category": "club", "description": "d"}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


RULE = {
    "department": "소프트웨어학과",
    "admissionYear": 2027,
    "totalCredits": 130,
    "categoryCredits": {"전공": 60, "교양": 36},
    "requiredCourses": ["SWE2001"],
    "recommendedCourses": {"1-1": ["GEDT001"]},
    "sourceUrl": "https://www.skku.edu/rules",
}


def test_graduation_rule_get_save_and_201_for_new(client):
    q = "department=소프트웨어학과&admissionYear=2027"
    seeded = client.get(f"{API}/admin/graduation-rules?{q}", headers=ADMIN)
    assert seeded.status_code == 200 and seeded.json()["totalCredits"] > 0
    upd = client.put(f"{API}/admin/graduation-rules", headers=ADMIN, json=RULE | {"totalCredits": 128})
    assert upd.status_code == 200
    assert client.get(f"{API}/admin/graduation-rules?{q}", headers=ADMIN).json()["totalCredits"] == 128
    new = client.put(f"{API}/admin/graduation-rules", headers=ADMIN, json=RULE | {"admissionYear": 2031})
    assert new.status_code == 201
    assert (
        client.get(f"{API}/admin/graduation-rules?department=없는학과&admissionYear=2027", headers=ADMIN).status_code
        == 404
    )


@pytest.mark.parametrize(
    "patch,field",
    [
        ({"totalCredits": -1}, "totalCredits"),
        ({"categoryCredits": {"전공": -3}}, "categoryCredits.전공"),
        ({"requiredCourses": ["not a code"]}, "requiredCourses.0"),
        ({"sourceUrl": "ftp://x"}, "sourceUrl"),
    ],
)
def test_graduation_rule_validation_422(client, patch, field):
    r = client.put(f"{API}/admin/graduation-rules", headers=ADMIN, json=RULE | patch)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert field in [f["field"] for f in r.json()["error"]["fields"]]


def test_admin_state_is_isolated_per_app_reset(client):
    client.delete(f"{API}/admin/crawl-targets/1", headers=ADMIN)
    from app import services

    services.reset_cache()
    ids = [t["targetId"] for t in client.get(f"{API}/admin/crawl-targets", headers=ADMIN).json()["targets"]]
    assert 1 in ids
