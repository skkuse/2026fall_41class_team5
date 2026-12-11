"""DG-2 MOCK notification + push contract. Source: SDD 6.14 / Table 6.5. Push is faked (no VAPID, no delivery)."""

from typing import Literal

from pydantic import Field

from .common import ApiModel

Offset = Literal["D-7", "D-3", "D-1"]


class NotificationItem(ApiModel):
    notificationId: int
    title: str
    body: str
    targetType: Literal["notice", "activity"]
    targetId: int
    offset: Offset
    sentAt: str
    readAt: str | None = None


class NotificationList(ApiModel):
    notifications: list[NotificationItem]
    unreadCount: int
    notifyOffsets: list[Offset]
    mock: bool = True


class NotifySettings(ApiModel):
    notifyOffsets: list[Offset] = Field(min_length=1, max_length=3)


class VapidKey(ApiModel):
    publicKey: str
    mock: bool = True


class PushKeys(ApiModel):
    p256dh: str
    auth: str


class PushSubscriptionRequest(ApiModel):
    endpoint: str
    keys: PushKeys
    deviceInfo: str | None = None


class PushSubscriptionResponse(ApiModel):
    subscriptionId: int


class PushUnsubscribeRequest(ApiModel):
    endpoint: str
