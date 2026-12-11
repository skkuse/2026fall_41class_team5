"""Activities (F4). Routes: SDD 6.12."""

from fastapi import APIRouter, Depends

from app import services
from app.contracts import activity as A
from app.deps import current_user

router = APIRouter(prefix="/activities", tags=["activity"])
svc = lambda: services.get("activity")  # noqa: E731


@router.get("/recommendations", response_model=A.ActivityRecommendations)
def recommendations(category: str = "all", division: str | None = None, user_id: str = Depends(current_user)):
    return svc().recommendations(user_id, category, division)


@router.put("/club-divisions", response_model=A.ClubDivisionsResponse)
def club_divisions(body: A.ClubDivisionsRequest, user_id: str = Depends(current_user)):
    return svc().save_divisions(user_id, body)


@router.get("/history", response_model=A.ActivityHistory)
def history(user_id: str = Depends(current_user)):
    return svc().history(user_id)


@router.get("/{activity_id}", response_model=A.ActivityDetail)
def detail(activity_id: int, user_id: str = Depends(current_user)):
    return svc().detail(user_id, activity_id)


@router.post("/{activity_id}/feedback", response_model=A.FeedbackResponse, status_code=201)
def feedback(activity_id: int, body: A.FeedbackRequest, user_id: str = Depends(current_user)):
    return svc().feedback(user_id, activity_id, body)
