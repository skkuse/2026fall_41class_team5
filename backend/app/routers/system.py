"""Health + dev helpers. OWNER: P6."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import services
from app.deps import current_user
from app.fakes import state
from app.features.auth import config

router = APIRouter()


class Health(BaseModel):
    status: str
    modes: dict[str, str]  # per feature: fake | real. UI shows a "시연용 데이터" badge for fake.
    authentication: str


@router.get("/health", response_model=Health, tags=["system"])
def health():
    return Health(status="ok", modes=services.modes(), authentication=config.effective_mode())


@router.delete("/dev/state", status_code=204, tags=["system"], summary="Reset fake state for the caller")
def reset_state(user_id: str = Depends(current_user)):
    state.reset(user_id)
