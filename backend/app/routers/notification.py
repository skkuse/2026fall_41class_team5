"""DG-2 MOCK notifications + push. Routes: SDD 6.7 (알림 rows), 6.14. OWNER: P6."""

from fastapi import APIRouter, Depends, Response

from app import services
from app.contracts import notification as N
from app.deps import current_user

router = APIRouter(tags=["notification (MOCK)"])
svc = lambda: services.get("notification")  # noqa: E731


@router.get("/notifications", response_model=N.NotificationList)
def notifications(user_id: str = Depends(current_user)):
    return svc().list(user_id)


@router.put("/notifications/settings", response_model=N.NotifySettings)
def settings(body: N.NotifySettings, user_id: str = Depends(current_user)):
    return svc().update_settings(user_id, body)


@router.put("/notifications/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, user_id: str = Depends(current_user)):
    svc().mark_read(user_id, notification_id)


@router.get("/push/vapid-public-key", response_model=N.VapidKey)
def vapid_key(user_id: str = Depends(current_user)):
    return svc().vapid_key(user_id)


@router.post("/push/subscriptions", response_model=N.PushSubscriptionResponse, status_code=201)
def subscribe(body: N.PushSubscriptionRequest, response: Response, user_id: str = Depends(current_user)):
    result, created = svc().subscribe(user_id, body)
    response.status_code = 201 if created else 200
    return result


@router.delete("/push/subscriptions", status_code=204)
def unsubscribe(body: N.PushUnsubscribeRequest, user_id: str = Depends(current_user)):
    svc().unsubscribe(user_id, body.endpoint)
