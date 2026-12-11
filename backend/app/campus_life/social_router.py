from fastapi import APIRouter, Depends, Response

from app.deps import current_user

from .social import social_service

router = APIRouter(prefix="/social", tags=["campus-life-social-beta"])


@router.get("/profile")
def get_profile(user_id: str = Depends(current_user)):
    return social_service.own_profile(user_id)


@router.put("/profile")
def put_profile(body: dict, user_id: str = Depends(current_user)):
    return social_service.save_profile(user_id, body)


@router.get("/lounge")
def lounge(
    interest: str | None = None,
    exchange: bool = False,
    campus: str | None = None,
    user_id: str = Depends(current_user),
):
    return social_service.lounge(user_id, interest, exchange, campus)


@router.get("/meetups/mine")
def my_meetups(user_id: str = Depends(current_user)):
    return social_service.my_meetups(user_id)


@router.post("/meetups/{meetup_id}/cancel")
def cancel_meetup(meetup_id: str, user_id: str = Depends(current_user)):
    return social_service.cancel_meetup(user_id, meetup_id)


@router.post("/meetups/{meetup_id}/calendar")
def add_to_calendar(meetup_id: str, user_id: str = Depends(current_user)):
    return social_service.add_to_calendar(user_id, meetup_id)


@router.post("/meetups", status_code=201)
def create_meetup(body: dict, user_id: str = Depends(current_user)):
    return social_service.create_meetup(user_id, body)


@router.post("/meetups/{meetup_id}/applications", status_code=201)
def apply(meetup_id: str, user_id: str = Depends(current_user)):
    return social_service.apply(user_id, meetup_id)


@router.patch("/meetups/{meetup_id}/applications/{application_id}")
def decide(meetup_id: str, application_id: str, body: dict, user_id: str = Depends(current_user)):
    return social_service.decide(user_id, meetup_id, application_id, str(body.get("status", "")))


@router.delete("/meetups/{meetup_id}/applications/{application_id}", status_code=204)
def cancel(meetup_id: str, application_id: str, user_id: str = Depends(current_user)):
    social_service.cancel(user_id, meetup_id, application_id)
    return Response(status_code=204)


@router.post("/meetups/{meetup_id}/close")
def close(meetup_id: str, user_id: str = Depends(current_user)):
    return social_service.close(user_id, meetup_id)


@router.post("/block/{target_id}", status_code=204)
def block(target_id: str, user_id: str = Depends(current_user)):
    social_service.block(user_id, target_id)
    return Response(status_code=204)


@router.post("/report/{target_id}", status_code=204)
def report(target_id: str, body: dict, user_id: str = Depends(current_user)):
    social_service.report(user_id, target_id, str(body.get("reason", "")))
    return Response(status_code=204)


@router.get("/friends")
def friends(user_id: str = Depends(current_user)):
    return social_service.friends(user_id)


@router.get("/friends/requests")
def friend_requests(user_id: str = Depends(current_user)):
    return social_service.friend_requests(user_id)


@router.post("/friends/requests", status_code=201)
def request_friend(body: dict, user_id: str = Depends(current_user)):
    return social_service.request_friend(user_id, str(body.get("targetId", "")))


@router.post("/friends/requests/{request_id}/cancel", status_code=204)
def cancel_friend_request(request_id: str, user_id: str = Depends(current_user)):
    social_service.decide_friend(user_id, request_id, "cancel")
    return Response(status_code=204)


@router.post("/friends/requests/{request_id}/{action}")
def decide_friend(request_id: str, action: str, user_id: str = Depends(current_user)):
    if action not in {"accept", "decline"}:
        from app.errors import ApiError

        raise ApiError(404, "NOT_FOUND", "친구 요청 작업을 찾을 수 없어요.")
    return social_service.decide_friend(user_id, request_id, action)


@router.delete("/friends/{friend_id}", status_code=204)
def remove_friend(friend_id: str, user_id: str = Depends(current_user)):
    social_service.remove_friend(user_id, friend_id)
    return Response(status_code=204)


@router.post("/status", status_code=201)
def create_status(body: dict, user_id: str = Depends(current_user)):
    return social_service.status_create(user_id, body)


@router.patch("/status/{status_id}")
def update_status(status_id: str, body: dict, user_id: str = Depends(current_user)):
    return social_service.update_status(user_id, status_id, body)


@router.delete("/status/{status_id}", status_code=204)
def delete_status(status_id: str, user_id: str = Depends(current_user)):
    social_service.delete_status(user_id, status_id)
    return Response(status_code=204)


@router.get("/users/{target_id}/status")
def read_status(target_id: str, user_id: str = Depends(current_user)):
    return social_service.user_status(user_id, target_id)
