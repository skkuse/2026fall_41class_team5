"""Request dependencies. `current_user` is the ONLY place that decides who the caller is.

Session mode (default): the caller is the user owning a valid, unexpired, unrevoked server-side session. The token
arrives as `Authorization: Bearer <token>` (SDD 6.4) or as the HttpOnly `cp_session` cookie set by login/signup
(browser). Bodies, URIs and headers such as X-Dev-User never choose the user. Cookie-authenticated state-changing
requests must come from an allowed Origin (CSRF); bearer requests need no such check.

dev-header mode: `X-Dev-User: <id>` (default demo-user), accepted ONLY when CP_AUTH_MODE=dev-header and CP_ENV=dev.
Ids starting with `new-` start un-onboarded in fake mode. See app/features/auth/config.py.
"""

import re

from fastapi import Depends, Header, Request, Response

from app import services
from app.errors import ApiError
from app.features.auth import config

_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
COOKIE = "cp_session"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def request_token(request: Request, authorization: str | None) -> tuple[str | None, bool]:
    """(token, came_from_cookie). Bearer wins over the cookie."""
    if (token := bearer_token(authorization)) is not None:
        return token, False
    return request.cookies.get(COOKIE) or None, True


def _origin_ok(origin: str, host: str) -> bool:
    """Same origin as the Host we were reached on (reverse proxy / vite proxy), or an explicitly allowed origin."""
    origin = origin.rstrip("/")
    return origin in config.allowed_origins() or (bool(host) and origin.split("://", 1)[-1] == host)


def check_same_origin(request: Request) -> None:
    """CSRF guard for cookie credentials on unsafe methods: Origin must be an allowed one, never cross-site."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    site = request.headers.get("sec-fetch-site")
    if origin is None or site == "cross-site":
        raise ApiError(403, "CSRF_REJECTED", "허용되지 않은 출처의 요청이에요.")
    # Sec-Fetch-Site is set by the browser itself (page JS cannot forge it); same-origin covers dev/reverse proxies
    # that rewrite Host. Otherwise the Origin must match the Host or an explicitly allowed origin.
    if site != "same-origin" and not _origin_ok(origin, request.headers.get("host", "")):
        raise ApiError(403, "CSRF_REJECTED", "허용되지 않은 출처의 요청이에요.")


def origin_guard(request: Request) -> None:
    """Unauthenticated POSTs (login/signup/codes): browsers always send Origin; if present it must be ours."""
    if config.header_allowed() or request.headers.get("origin") is None:
        return
    check_same_origin(request)


def cookie_auth_guard(request: Request, token: str | None, from_cookie: bool) -> None:
    if from_cookie and token and not config.header_allowed():
        check_same_origin(request)


def _secure(request: Request) -> bool:
    return request.url.scheme == "https" or not config.is_local_host(request.headers.get("host", ""))


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    """HttpOnly (no JS access), SameSite=Lax, Secure unless served from localhost, 30 days (FR-COM-04)."""
    response.set_cookie(
        COOKIE, token, max_age=30 * 24 * 3600, httponly=True, samesite="lax", secure=_secure(request), path="/"
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=_secure(request))


def client_address(request: Request) -> str | None:
    # No X-Forwarded-For: spoofable unless a trusted proxy is configured (documented limitation).
    return request.client.host if request.client else None


def _unauthenticated() -> ApiError:
    return ApiError(401, "TOKEN_INVALID", "인증이 필요해요.")


def current_user(
    request: Request,
    x_dev_user: str = Header(default="demo-user"),
    authorization: str | None = Header(default=None),
) -> str:
    token, from_cookie = request_token(request, authorization)
    if config.header_allowed():
        if token is not None and not from_cookie:
            # DG-2 MOCK tokens (dev-header mode only). A bad token is a 401; it never falls back to the header.
            user_id = services.get("auth").resolve_token(token)
            if user_id is None:
                raise ApiError(401, "TOKEN_INVALID", "로그인이 만료되었거나 유효하지 않아요.")
            return user_id
        if not _ID.match(x_dev_user):
            raise ApiError(401, "TOKEN_INVALID", "잘못된 개발용 사용자 ID예요.")
        return x_dev_user
    if token is None:
        raise _unauthenticated()
    if from_cookie:
        check_same_origin(request)
    user_id = services.get("auth").resolve_token(token)
    if user_id is None:
        raise ApiError(401, "TOKEN_INVALID", "로그인이 만료되었거나 유효하지 않아요.")
    return user_id


def current_admin(user_id: str = Depends(current_user)) -> str:
    """FR-ADM-01 / NFR-SEC-02. The role is read from the server-side user record, never from the request."""
    if services.get("auth").role_of(user_id) != "admin":
        raise ApiError(403, "FORBIDDEN", "관리자만 사용할 수 있어요.")
    return user_id
