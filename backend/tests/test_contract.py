"""Contract guards: SDD route coverage, error format, OpenAPI contains SSE schemas, no drift."""

import json
import subprocess
import sys
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parents[2]

# (method, path) from SDD Table 6.5 for the MVP scope (auth/admin/push intentionally absent: DG-2)
REQUIRED = [
    ("get", "/api/v1/users/me"),
    ("get", "/api/v1/departments"),
    ("get", "/api/v1/onboarding/draft"),
    ("put", "/api/v1/onboarding/draft"),
    ("post", "/api/v1/onboarding/complete"),
    ("get", "/api/v1/profile"),
    ("put", "/api/v1/profile"),
    ("post", "/api/v1/completed-courses/extract/text"),
    ("post", "/api/v1/completed-courses/extract/pdf"),
    ("get", "/api/v1/courses/search"),
    ("get", "/api/v1/completed-courses"),
    ("put", "/api/v1/completed-courses"),
    ("get", "/api/v1/briefings/today"),
    ("post", "/api/v1/briefings/{briefing_id}/view"),
    ("put", "/api/v1/briefings/{briefing_id}/pin"),
    ("get", "/api/v1/guide/categories"),
    ("get", "/api/v1/guide/cards"),
    ("get", "/api/v1/guide/cards/{card_id}"),
    ("get", "/api/v1/guide/checklist"),
    ("put", "/api/v1/guide/checklist/{item_id}"),
    ("post", "/api/v1/chat/messages"),
    ("put", "/api/v1/chat/messages/{chat_id}/rating"),
    ("post", "/api/v1/chat/messages/{chat_id}/pin"),
    ("get", "/api/v1/activities/recommendations"),
    ("put", "/api/v1/activities/club-divisions"),
    ("get", "/api/v1/activities/{activity_id}"),
    ("post", "/api/v1/activities/{activity_id}/feedback"),
    ("get", "/api/v1/activities/history"),
    ("post", "/api/v1/timetables/generate"),
    ("post", "/api/v1/timetables/{timetable_id}/save"),
    ("get", "/api/v1/timetables/saved"),
]


def test_sdd_routes_present():
    paths = app.openapi()["paths"]
    missing = [(m, p) for m, p in REQUIRED if m not in paths.get(p, {})]
    assert not missing, f"routes missing vs SDD 6.5: {missing}"


def test_openapi_contains_sse_event_schemas():
    schemas = app.openapi()["components"]["schemas"]
    for name in ("StatusEvent", "DeltaEvent", "ResetEvent", "DoneEvent", "ErrorEvent"):
        assert name in schemas


def test_error_format_is_sdd_table_6_2(client):
    r = client.get("/api/v1/guide/cards/999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.post("/api/v1/chat/messages", json={"sessionId": "s", "question": ""})
    body = r.json()["error"]
    assert r.status_code == 400 and body["code"] == "VALIDATION_ERROR" and body["fields"][0]["field"]


def test_committed_contracts_have_no_drift():
    script = ROOT / "scripts" / "export_contracts.py"
    out = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_examples_are_valid_json():
    for f in (ROOT / "contracts" / "examples").glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        assert {"request", "status", "response"} <= data.keys(), f.name
