import os

os.environ["CP_MODE"] = "fake"
os.environ["CP_ENV"] = "dev"
os.environ["CP_AUTH_MODE"] = "dev-header"  # legacy suites use X-Dev-User; real auth tests live in tests/auth

import pytest
from fastapi.testclient import TestClient

from app import services
from app.fakes import state
from app.main import app

API = "/api/v1"


@pytest.fixture(autouse=True)
def _clean():
    state.reset()
    services.reset_cache()
    yield
    state.reset()


@pytest.fixture
def client():
    return TestClient(app)


def sse(client, question, user="demo-user", session="s1"):
    """Return list of (event, data_dict_or_None); ping comments are returned as ('ping', None)."""
    import json

    with client.stream(
        "POST", f"{API}/chat/messages", json={"sessionId": session, "question": question}, headers={"X-Dev-User": user}
    ) as r:
        assert r.status_code == 200, r.read()
        body = "".join(r.iter_text())
    events = []
    for block in body.split("\n\n"):
        if block.startswith(": ping"):
            events.append(("ping", None))
        elif block.strip():
            lines = block.split("\n")
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events
