"""Notification dispatcher with night-time deferral (FR-NOT-06, NFR-PER-14). OWNER: P6.

DG-2: there is still no Web Push delivery. A dispatched notification is written as one JSON file per
(user, notification) into the push outbox (CP_PUSH_OUTBOX_DIR, default backend/.outbox/push/, gitignored),
the same way the auth mailer handles e-mail until a real provider is approved.

Rules
- A notification is due at its `sentAt` (Korean time).
- Between 22:00 and 08:00 KST nothing is sent; due items wait and go out on the first run from 08:00.
- Each (user, notification) is sent at most once (FR-NOT-03), even across restarts.
- Only users with a stored push subscription get a push; the in-app list does not depend on this.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from app.contracts import notification as N

from .store import NotificationStore

KST = timezone(timedelta(hours=9))
QUIET_START = time(22, 0)
QUIET_END = time(8, 0)


def in_quiet_hours(moment: datetime) -> bool:
    """22:00 (inclusive) to 08:00 (exclusive), Korean time."""
    local = moment.astimezone(KST).time()
    return local >= QUIET_START or local < QUIET_END


def quiet_hours_end(moment: datetime) -> datetime:
    """When a push held at `moment` may go out: `moment` itself outside quiet hours, else the next 08:00 KST."""
    local = moment.astimezone(KST)
    if not in_quiet_hours(local):
        return local
    day = local.date() if local.time() < QUIET_END else local.date() + timedelta(days=1)
    return datetime.combine(day, QUIET_END, KST)


def default_outbox() -> Path:
    configured = os.getenv("CP_PUSH_OUTBOX_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[3] / ".outbox" / "push"


@dataclass
class DispatchResult:
    sent: list[int] = field(default_factory=list)
    deferred: list[int] = field(default_factory=list)
    not_due: list[int] = field(default_factory=list)
    already_sent: list[int] = field(default_factory=list)
    resume_at: str | None = None  # when deferred items may go out

    def counts(self) -> dict[str, int | str | None]:
        return {
            "sent": len(self.sent),
            "deferred": len(self.deferred),
            "notDue": len(self.not_due),
            "alreadySent": len(self.already_sent),
            "resumeAt": self.resume_at,
        }


class NotificationDispatcher:
    def __init__(self, store: NotificationStore, outbox: Path | None = None) -> None:
        self.store = store
        self.outbox = outbox or default_outbox()

    def dispatch(self, user_id: str, items: list[N.NotificationItem], now: datetime) -> DispatchResult:
        result = DispatchResult()
        subscriptions = self.store.subscriptions(user_id)
        if not subscriptions:
            return result
        quiet = in_quiet_hours(now)
        for item in sorted(items, key=lambda n: (n.sentAt, n.notificationId)):
            if self.store.dispatched_at(user_id, item.notificationId):
                result.already_sent.append(item.notificationId)
            elif datetime.fromisoformat(item.sentAt) > now:
                result.not_due.append(item.notificationId)
            elif quiet:
                result.deferred.append(item.notificationId)
            else:
                self._write(user_id, item, [int(s["id"]) for s in subscriptions], now)
                self.store.mark_dispatched(user_id, item.notificationId, now.isoformat())
                result.sent.append(item.notificationId)
        if result.deferred:
            result.resume_at = quiet_hours_end(now).isoformat()
        return result

    def _write(self, user_id: str, item: N.NotificationItem, subscription_ids: list[int], now: datetime) -> None:
        self.outbox.mkdir(parents=True, exist_ok=True)
        path = self.outbox / f"{now.astimezone(KST):%Y%m%dT%H%M%S}-{user_id}-{item.notificationId}.json"
        payload = {
            "mock": True,
            "channel": "web-push (not delivered, DG-2)",
            "userId": user_id,
            "subscriptionIds": subscription_ids,
            "notificationId": item.notificationId,
            "title": item.title,
            "body": item.body,
            "dueAt": item.sentAt,
            "dispatchedAt": now.isoformat(),
        }
        path.write_text(json.dumps(payload, ensure_ascii=False))
        path.chmod(0o600)
