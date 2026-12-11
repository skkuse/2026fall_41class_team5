"""Repository guardrails enforced in CI (plan: 'OpenAI SDK only in app/agent/core')."""

import re
import subprocess
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent


def test_openai_only_imported_in_agent_core():
    pattern = re.compile(r"^\s*(import|from)\s+openai\b", re.M)
    bad = [
        str(p.relative_to(BACKEND))
        for p in (BACKEND / "app").rglob("*.py")
        if pattern.search(p.read_text(encoding="utf-8")) and "app/agent/core" not in p.as_posix()
    ]
    assert not bad, f"openai imported outside app/agent/core: {bad}"


def test_routers_depend_only_on_ports_and_services():
    """Routers must not import fakes or features directly (swap-ability)."""
    pattern = re.compile(r"^\s*(from|import)\s+app\.(fakes|features)\b", re.M)
    bad = [
        p.name
        for p in (BACKEND / "app" / "routers").glob("*.py")
        if pattern.search(p.read_text(encoding="utf-8")) and p.name != "system.py"
    ]
    assert not bad, f"routers import fakes/features directly: {bad}"


def test_no_secrets_or_private_data_tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        return  # not a git checkout
    forbidden = re.compile(r"(^|/)(\.env(\..*)?|.*\.db|.*\.sqlite3?|.*\.pem|.*\.key|private_data/.*|강의평/.*)$")
    bad = [f for f in out.stdout.splitlines() if forbidden.search(f) and not f.endswith(".env.example")]
    assert not bad, f"forbidden files tracked: {bad}"


def test_global_real_mode_keeps_dg2_features_mock(monkeypatch):
    from app import services

    monkeypatch.setenv("CP_MODE", "real")
    assert services.mode("timetable") == "real"
    assert all(services.mode(f) == "fake" for f in services.MOCK_ONLY)
