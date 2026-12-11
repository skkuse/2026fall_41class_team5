"""The beta timetable routes are hidden from the OpenAPI schema, so the access-control walk does not see them."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ROUTES = [
    ("GET", "/timetables/beta/courses"),
    ("GET", "/timetables/beta/draft"),
    ("POST", "/timetables/beta/draft/1"),
    ("DELETE", "/timetables/beta/draft/1"),
]


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_beta_timetable_routes_require_credentials(monkeypatch, tmp_path, method, path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_AUTH_MODE", "session")
    monkeypatch.setenv("CP_DB", str(tmp_path / "beta.db"))
    client = TestClient(create_app())

    for headers in ({}, {"X-Dev-User": "demo-user"}, {"Authorization": "Bearer forged"}):
        response = client.request(method, f"/api/v1{path}", headers=headers)
        assert response.status_code == 401, (headers, response.status_code)
        assert response.json()["error"]["code"] == "TOKEN_INVALID"
