"""scripts/check_feed.py against a local synthetic server: never prints the secret URL, never follows redirects."""

import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check_feed.py"
CALENDAR = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:a\r\nSUMMARY:hidden-title\r\nDTSTART:20261210T030000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
SECRET = "secret-token-123"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        kind = self.path.split("/")[1]
        status = {"ok": 200, "login": 200, "moved": 302, "denied": 403}[kind]
        self.send_response(status)
        if kind == "moved":
            self.send_header("Location", "/ok/elsewhere")
        self.send_header("Content-Type", "text/calendar" if kind == "ok" else "text/html")
        self.end_headers()
        self.wfile.write(CALENDAR if kind == "ok" else b"<html>sign in</html>")

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def run(tmp_path, url, *extra):
    (tmp_path / "url.txt").write_text(url)
    done = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path / "url.txt"), *extra], capture_output=True, text=True, timeout=60
    )
    output = done.stdout + done.stderr
    assert SECRET not in output and "hidden-title" not in output
    return done.returncode, output


@pytest.mark.parametrize(
    ("kind", "code", "expected"),
    [
        ("ok", 0, "iCalendar: True"),
        ("login", 1, "iCalendar: False"),
        ("moved", 1, "status 302"),
        ("denied", 1, "STOP"),
    ],
)
def test_answers_are_classified(tmp_path, base, kind, code, expected):
    got, output = run(tmp_path, f"{base}/{kind}/{SECRET}", "--allow-local")
    assert (got, expected in output) == (code, True), output


def test_comparison_counts_changes(tmp_path, base):
    earlier = tmp_path / "earlier.ics"
    earlier.write_bytes(CALENDAR.replace(b"T030000Z", b"T040000Z"))
    _, output = run(tmp_path, f"{base}/ok/{SECRET}", "--allow-local", "--compare", str(earlier))
    assert "added 0, gone 0, changed 1" in output


def test_only_icampus_hosts_are_contacted(tmp_path, base):
    for url in (f"{base}/ok/{SECRET}", f"https://example.com/{SECRET}", f"http://canvas.skku.edu/{SECRET}"):
        assert run(tmp_path, url)[0] == 2
