"""Auth routes. Routes: SDD 6.7 (auth rows), 6.8. OWNER: P6. Real service in session mode, Fake in dev-header mode."""

from fastapi import APIRouter, Depends, Header, Request, Response

from app import services
from app.contracts import auth as A
from app.deps import (
    clear_session_cookie,
    client_address,
    cookie_auth_guard,
    current_user,
    origin_guard,
    request_token,
    set_session_cookie,
)

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["auth"])
svc = lambda: services.get("auth")  # noqa: E731


def _with_cookie(response: Response, request: Request, session: A.AuthSession) -> A.AuthSession:
    if not session.mock:  # the Fake (dev-header) issues demo tokens only; no cookie
        set_session_cookie(response, request, session.accessToken)
    return session


@router.post("/email-codes", response_model=A.EmailCodeResponse, status_code=201)
def email_codes(body: A.EmailCodeRequest, request: Request):
    origin_guard(request)
    return svc().send_code(body, client=client_address(request))


@router.post("/signup", response_model=A.AuthSession, status_code=201)
def signup(body: A.SignupRequest, request: Request, response: Response):
    origin_guard(request)
    return _with_cookie(response, request, svc().signup(body, client=client_address(request)))


@router.post("/login", response_model=A.AuthSession)
def login(body: A.LoginRequest, request: Request, response: Response):
    origin_guard(request)
    return _with_cookie(response, request, svc().login(body, client=client_address(request)))


@router.post("/logout", status_code=204)
def logout(request: Request, authorization: str | None = Header(default=None)):
    token, from_cookie = request_token(request, authorization)
    cookie_auth_guard(request, token, from_cookie)
    svc().logout(token)
    response = Response(status_code=204)
    clear_session_cookie(response, request)
    return response


@router.post("/password-reset", response_model=A.MessageResponse)
def password_reset(body: A.PasswordResetRequest, request: Request):
    origin_guard(request)
    return svc().reset_password(body, client=client_address(request))


@me_router.put("/users/me/password", response_model=A.MessageResponse)
def change_password(
    body: A.PasswordChangeRequest,
    request: Request,
    user_id: str = Depends(current_user),
    authorization: str | None = Header(default=None),
):
    token, _ = request_token(request, authorization)
    return svc().change_password(user_id, token, body)
