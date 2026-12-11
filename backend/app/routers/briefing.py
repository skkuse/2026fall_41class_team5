"""Today's Pick. Routes: SDD 6.10.1-2."""

from fastapi import APIRouter, Depends, Response

from app import services
from app.contracts import briefing as B
from app.deps import current_user

router = APIRouter(prefix="/briefings", tags=["briefing"])
svc = lambda: services.get("briefing")  # noqa: E731


@router.get("/today", response_model=B.BriefingToday)
def today(user_id: str = Depends(current_user)):
    return svc().today(user_id)


@router.post("/{briefing_id}/view", status_code=204)
def view(briefing_id: int, user_id: str = Depends(current_user)):
    svc().view(user_id, briefing_id)
    return Response(status_code=204)


@router.put("/{briefing_id}/pin", response_model=B.PinResponse)
def pin(briefing_id: int, body: B.PinRequest, user_id: str = Depends(current_user)):
    return svc().pin(user_id, briefing_id, body.pinned)
