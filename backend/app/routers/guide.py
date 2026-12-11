"""Living Guide. Routes: SDD 6.7 table, 6.10.3."""

from fastapi import APIRouter, Depends

from app import services
from app.contracts import guide as G
from app.deps import current_user

router = APIRouter(prefix="/guide", tags=["guide"])
svc = lambda: services.get("guide")  # noqa: E731


@router.get("/categories", response_model=G.GuideCategories)
def categories(user_id: str = Depends(current_user)):
    return svc().categories(user_id)


@router.get("/cards", response_model=G.GuideCardList)
def cards(category: str | None = None, user_id: str = Depends(current_user)):
    return svc().cards(user_id, category)


@router.get("/cards/{card_id}", response_model=G.GuideCardDetail)
def card(card_id: int, user_id: str = Depends(current_user)):
    return svc().card(user_id, card_id)


@router.get("/checklist", response_model=G.Checklist)
def checklist(user_id: str = Depends(current_user)):
    return svc().checklist(user_id)


@router.put("/checklist/{item_id}", response_model=G.ChecklistUpdateResponse)
def update_item(item_id: int, body: G.ChecklistUpdateRequest, user_id: str = Depends(current_user)):
    return svc().update_item(user_id, item_id, body)
