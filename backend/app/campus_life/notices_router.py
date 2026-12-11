from fastapi import APIRouter, Depends

from app.deps import current_user
from app.shared import profile_store

from .notices import verified

router = APIRouter(prefix="/campus", tags=["campus-life-beta"])


@router.get("/notices")
def notices(user_id: str = Depends(current_user)):
    profile = profile_store.get(user_id)
    return verified(list(getattr(profile, "interests", None) or []))
