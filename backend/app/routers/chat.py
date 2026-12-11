"""Ask Campus (SSE). Routes: SDD 6.5, 6.11. Pre-stream errors -> HTTP status; later -> ErrorEvent."""

import asyncio
from typing import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app import services
from app.contracts import chat as C
from app.deps import current_user

router = APIRouter(prefix="/chat/messages", tags=["chat"])
svc = lambda: services.get("chat")  # noqa: E731
TIMEOUT_SECONDS = 30
PING_SECONDS = 10


def frame(event: C.ChatEvent) -> str:
    return f"event: {event.EVENT}\ndata: {event.model_dump_json()}\n\n"


async def _stream(first: C.ChatEvent, rest: AsyncIterator[C.ChatEvent]) -> AsyncIterator[str]:
    yield frame(first)
    done = isinstance(first, (C.DoneEvent, C.ErrorEvent))
    loop = asyncio.get_running_loop()
    deadline = loop.time() + TIMEOUT_SECONDS
    nxt = None
    while not done:
        nxt = nxt or asyncio.ensure_future(rest.__anext__())
        remaining = deadline - loop.time()
        if remaining <= 0:
            nxt.cancel()
            yield frame(
                C.ErrorEvent(
                    code="TIMEOUT", message="답변 시간이 너무 오래 걸려요. 다시 시도해 주세요.", retryable=True
                )
            )
            return
        finished, _ = await asyncio.wait({nxt}, timeout=min(PING_SECONDS, remaining))
        if not finished:
            yield ": ping\n\n"
            continue
        try:
            event = nxt.result()
        except StopAsyncIteration:
            return
        nxt = None
        yield frame(event)
        done = isinstance(event, (C.DoneEvent, C.ErrorEvent))


@router.post(
    "",
    summary="Ask a question; answer streams as SSE (events: status, delta, reset, done, error)",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "SSE stream. See components.schemas.*Event"}},
)
async def ask(body: C.ChatRequest, user_id: str = Depends(current_user)):
    stream = svc().ask(user_id, body.sessionId, body.question)
    first = await stream.__anext__()  # ApiError raised here becomes a normal HTTP error
    return StreamingResponse(
        _stream(first, stream),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.put("/{chat_id}/rating", response_model=C.RatingResponse)
def rate(chat_id: int, body: C.RatingRequest, user_id: str = Depends(current_user)):
    return svc().rate(user_id, chat_id, body.rating)


@router.post("/{chat_id}/pin", response_model=C.ChatPinResponse, status_code=201)
def pin(chat_id: int, user_id: str = Depends(current_user)):
    chat_service = svc()
    if hasattr(chat_service, "pin_to_briefing"):
        return chat_service.pin_to_briefing(user_id, chat_id, services.get("briefing"))
    return services.get("briefing").pin_from_chat(user_id, chat_id)
