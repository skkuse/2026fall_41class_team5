"""FakeNotificationService (DG-2 MOCK).

In-app notifications are generated on read from the user's pinned briefing deadlines (FR-NOT-02), one per
(item, offset) so repeats never appear (FR-NOT-03). Push subscribe/unsubscribe only stores a record: nothing is
ever delivered and there is no VAPID key pair. `dispatch` hands due items to the dispatcher, which holds them
between 22:00 and 08:00 KST (FR-NOT-06) and writes them to the push outbox instead of delivering them.
"""

from datetime import date, datetime, time, timedelta

from app import services
from app.contracts import notification as N
from app.errors import ApiError
from app.features.notification.dispatcher import DispatchResult, NotificationDispatcher
from app.features.notification.store import NotificationStore

from . import state

DEFAULT_OFFSETS: list[N.Offset] = ["D-3", "D-1"]
MAX_SUBSCRIPTIONS = 3
MOCK_VAPID_KEY = "MOCK-VAPID-PUBLIC-KEY-NOT-A-REAL-KEY"


def _days(offset: str) -> int:
    return int(offset[2:])


class FakeNotificationService:
    def __init__(self) -> None:
        self._store = NotificationStore()
        self._subs: dict[str, list[dict]] = {}
        self._dispatcher = NotificationDispatcher(self._store)

    def _offsets_for(self, user_id: str) -> list[N.Offset]:
        return self._store.offsets(user_id, DEFAULT_OFFSETS)

    def _generate(self, user_id: str) -> list[N.NotificationItem]:
        try:
            cards = services.get("briefing").today(user_id).briefings
        except ApiError:  # e.g. ONBOARDING_REQUIRED -> nothing to notify about yet
            return []
        out: dict[int, N.NotificationItem] = {}
        for card in cards:
            if not card.isPinned or card.dday is None or card.deadline is None or card.dday < 0:
                continue
            for off in self._offsets_for(user_id):
                if card.dday > _days(off):
                    continue
                nid = card.briefingId * 100 + _days(off)
                sent = datetime.combine(
                    date.fromisoformat(card.deadline) - timedelta(days=_days(off)), time(8), state.KST
                )
                out[nid] = N.NotificationItem(
                    notificationId=nid,
                    title=f"[{off}] {card.title}",
                    body=f"마감까지 {card.dday}일 남았어요.",
                    targetType="notice",
                    targetId=card.briefingId,
                    offset=off,
                    sentAt=sent.isoformat(),
                    readAt=self._store.read_at(user_id, nid),
                )
        return sorted(out.values(), key=lambda n: (n.sentAt, n.notificationId), reverse=True)

    def list(self, user_id):
        items = self._generate(user_id)
        return N.NotificationList(
            notifications=items,
            unreadCount=sum(1 for n in items if n.readAt is None),
            notifyOffsets=self._offsets_for(user_id),
        )

    def mark_read(self, user_id, notification_id):
        if notification_id not in {n.notificationId for n in self._generate(user_id)}:
            raise ApiError(404, "NOT_FOUND", "알림을 찾을 수 없어요.")
        self._store.mark_read(user_id, notification_id, state.now_iso())

    def update_settings(self, user_id, req):
        unique = list(dict.fromkeys(req.notifyOffsets))
        offsets = sorted(unique, key=lambda o: -_days(o))
        self._store.set_offsets(user_id, offsets)
        return N.NotifySettings(notifyOffsets=offsets)

    def vapid_key(self, user_id):
        return N.VapidKey(publicKey=MOCK_VAPID_KEY)

    def subscribe(self, user_id, req):
        if not req.endpoint.startswith("https://") or not req.keys.p256dh or not req.keys.auth:
            raise ApiError(400, "INVALID_SUBSCRIPTION", "푸시 구독 정보 형식이 올바르지 않아요.")
        subscription_id, created = self._store.add_subscription(user_id, req.endpoint)
        self._subs[user_id] = self._store.subscriptions(user_id)
        return N.PushSubscriptionResponse(subscriptionId=subscription_id), created

    def unsubscribe(self, user_id, endpoint):
        self._store.remove_subscription(user_id, endpoint)
        self._subs[user_id] = self._store.subscriptions(user_id)

    def dispatch(self, user_id: str, now: datetime | None = None) -> DispatchResult:
        """Send this user's due notifications to the push outbox, holding them during quiet hours."""
        return self._dispatcher.dispatch(user_id, self._generate(user_id), now or datetime.now(state.KST))

    def dispatch_all(self, now: datetime | None = None) -> dict[str, DispatchResult]:
        moment = now or datetime.now(state.KST)
        return {user_id: self.dispatch(user_id, moment) for user_id in self._store.subscribed_users()}
