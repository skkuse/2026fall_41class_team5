"""Beta routes are served with CP_BETA=1 but never become part of the official API contract."""

import re

from fastapi.testclient import TestClient

import app.main
from app.campus_life.notices_router import router as notices_router
from app.campus_life.router import router as events_router
from app.campus_life.social_router import router as social_router


def test_beta_routes_stay_out_of_the_official_schema(monkeypatch):
    monkeypatch.delenv("CP_BETA", raising=False)
    official = set(app.main.create_app().openapi()["paths"])
    monkeypatch.setenv("CP_BETA", "1")
    beta = app.main.create_app()

    assert set(beta.openapi()["paths"]) == official
    assert any("/social/lounge" in getattr(route, "path", "") for route in beta.routes)


def test_every_beta_route_requires_credentials(monkeypatch, tmp_path):
    """The access-control suite walks the OpenAPI schema, which no longer lists these routes."""
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_ENV", "dev")
    monkeypatch.setenv("CP_AUTH_MODE", "session")
    monkeypatch.setenv("CP_DB", str(tmp_path / "beta.db"))
    routes = [r for router in (events_router, notices_router, social_router) for r in router.routes]
    timetable = [("GET", "/timetables/beta/courses"), ("GET", "/timetables/beta/draft")]
    timetable += [("POST", "/timetables/beta/draft/1"), ("DELETE", "/timetables/beta/draft/1")]
    operations = [(m, re.sub(r"\{[^}]+\}", "1", r.path)) for r in routes for m in r.methods] + timetable
    assert len(operations) >= 25

    client = TestClient(app.main.create_app())
    for method, path in operations:
        for headers in ({}, {"X-Dev-User": "demo-user"}, {"Authorization": "Bearer forged"}):
            body = {} if method != "GET" else None
            response = client.request(method, f"/api/v1{path}", headers=headers, json=body)
            assert response.status_code == 401, (method, path, headers, response.status_code)
