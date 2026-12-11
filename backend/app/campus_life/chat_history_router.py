"""Ask Campus conversation history (beta). The signed-in user only ever sees their own conversations.

Routes: GET /chat/sessions (recent first) · GET /chat/sessions/{id} (turns) · PATCH /chat/sessions/{id} {title}
· DELETE /chat/sessions/{id}. Another user's session id answers 404, the same as a missing one.
"""

from fastapi import APIRouter, Depends, Response

from app import services
from app.deps import current_user
from app.errors import ApiError

router = APIRouter(prefix="/chat/sessions", tags=["chat-history-beta"])


def _svc():
    chat = services.get("chat")
    if not hasattr(chat, "sessions"):
        raise ApiError(404, "NOT_FOUND", "대화 기록을 쓸 수 없는 모드예요.")
    return chat


@router.get("")
def list_sessions(user_id: str = Depends(current_user)):
    return {"sessions": _svc().sessions(user_id)}


@router.get("/{session_id}")
def get_session(session_id: str, user_id: str = Depends(current_user)):
    return _svc().session(user_id, session_id)


@router.patch("/{session_id}")
def rename_session(session_id: str, body: dict, user_id: str = Depends(current_user)):
    return _svc().rename_session(user_id, session_id, str(body.get("title", "")))


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: str, user_id: str = Depends(current_user)):
    _svc().delete_session(user_id, session_id)
    return Response(status_code=204)
