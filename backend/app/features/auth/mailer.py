"""Pluggable EmailSender. Only development senders exist: real SMTP/SES is an external service => Decision Gate.

CP_EMAIL_MODE=outbox   (default) write one JSON file per mail into CP_OUTBOX_DIR (default backend/.outbox/, gitignored)
CP_EMAIL_MODE=console  print the mail to stdout (dev only)
Allowed only when CP_ENV is dev or demo. In prod no sender exists => MailUnavailable (HTTP 503 MAIL_UNAVAILABLE).
Any other value (smtp, ses, ...) is refused at startup.
"""

import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol


class MailUnavailable(Exception):
    pass


class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class OutboxSender:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def send(self, to: str, subject: str, body: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        path = self.directory / f"{now:%Y%m%dT%H%M%S%f}-{secrets.token_hex(3)}.json"
        path.write_text(
            json.dumps({"to": to, "subject": subject, "body": body, "at": now.isoformat()}, ensure_ascii=False)
        )
        path.chmod(0o600)


class ConsoleSender:
    def send(self, to: str, subject: str, body: str) -> None:
        print(f"[dev mail] to={to} subject={subject}\n{body}", file=sys.stderr)


class UnavailableSender:
    def send(self, to: str, subject: str, body: str) -> None:
        raise MailUnavailable("no mail provider is configured (decision gate required)")


def build_sender() -> EmailSender:
    mode = os.getenv("CP_EMAIL_MODE", "outbox")
    if mode not in ("outbox", "console"):
        raise RuntimeError(
            f"CP_EMAIL_MODE={mode!r} is not implemented: real email delivery needs a decision gate approval"
        )
    if os.getenv("CP_ENV", "dev") not in ("dev", "demo"):
        return UnavailableSender()
    if mode == "console":
        return ConsoleSender()
    default = Path(__file__).resolve().parents[3] / ".outbox"
    return OutboxSender(Path(os.getenv("CP_OUTBOX_DIR") or default))
