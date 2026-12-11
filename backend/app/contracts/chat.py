"""Ask Campus. Source: SDD 6.5 (SSE), 6.11; plan F2 (status.detail, ping, deadlineNoticeId)."""

from typing import ClassVar, Literal

from pydantic import Field

from .common import ApiModel, IsoDate


class ChatRequest(ApiModel):
    sessionId: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=500)


class Source(ApiModel):
    title: str
    url: str
    postedAt: IsoDate | None = None  # null -> UI shows "게시일 정보 없음"


class Department(ApiModel):
    name: str
    contact: str


# ---- SSE events: one class per event name. `EVENT` is the SSE `event:` line. ----
class StatusEvent(ApiModel):
    EVENT: ClassVar[str] = "status"
    stage: Literal["searching", "verifying", "retrying"]
    detail: str | None = None


class DeltaEvent(ApiModel):
    EVENT: ClassVar[str] = "delta"
    text: str  # Markdown fragment that already passed the Verifier


class ResetEvent(ApiModel):
    EVENT: ClassVar[str] = "reset"


class DoneEvent(ApiModel):
    EVENT: ClassVar[str] = "done"
    chatId: int
    status: Literal["answered", "held", "out_of_scope"]
    sources: list[Source] = []
    department: Department | None = None  # required when held
    deadline: IsoDate | None = None
    deadlineNoticeId: int | None = None


class ErrorEvent(ApiModel):
    EVENT: ClassVar[str] = "error"
    code: Literal["LLM_UNAVAILABLE", "SEARCH_UNAVAILABLE", "TIMEOUT"]
    message: str
    retryable: bool


ChatEvent = StatusEvent | DeltaEvent | ResetEvent | DoneEvent | ErrorEvent


class RatingRequest(ApiModel):
    rating: Literal["up", "down"]


class RatingResponse(ApiModel):
    chatId: int
    rating: Literal["up", "down"]
    reviewCaseCreated: bool


class ChatPinResponse(ApiModel):
    briefingId: int
    isPinned: bool
