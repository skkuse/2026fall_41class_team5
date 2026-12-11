"""FakeAuthService (DG-2 MOCK), used ONLY with CP_AUTH_MODE=dev-header + CP_ENV=dev. NOT real security.

- No mail is sent. The only valid code is DEMO_CODE and the UI shows it as MOCK.
- Passwords are validated for shape and then discarded. Emails are kept only as SHA-256 digests.
- Tokens are random strings held in process memory; they die on restart.
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from app.contracts import auth as A
from app.contracts.common import FieldError
from app.errors import ApiError

from . import state

DEMO_CODE = "123456"
CODE_TTL = timedelta(minutes=5)
RESEND_AFTER = timedelta(minutes=1)
TOKEN_TTL = timedelta(days=30)
LOCK_AFTER, LOCK_FOR = 5, timedelta(minutes=10)
MAX_CODE_ATTEMPTS = 5
# Fixed demo accounts (fake addresses). The admin role exists ONLY for demo-admin.
DEMO_ACCOUNTS = {"student@skku.edu": "demo-user", "admin@skku.edu": "demo-admin"}
ADMIN_IDS = frozenset({"demo-admin"})
NOTICE = "MOCK: 메일은 발송되지 않아요. 데모용 인증 코드는 123456 이에요."


def _digest(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def _check_password(password: str, field: str) -> None:
    ok = re.search(r"[A-Za-z]", password) and re.search(r"\d", password) and re.search(r"[^A-Za-z0-9]", password)
    if not ok:
        raise ApiError(
            400,
            "VALIDATION_ERROR",
            "입력값을 확인해 주세요.",
            fields=[FieldError(field=field, message="영문·숫자·특수문자를 모두 포함해야 해요.")],
        )


class FakeAuthService:
    def __init__(self) -> None:
        self._accounts: dict[str, str] = {}  # sha256(email) -> userId
        self._sent: dict[tuple[str, str], dict] = {}  # (digest, purpose) -> code record
        self._tokens: dict[str, tuple[str, datetime]] = {}
        self._failures: dict[str, tuple[int, datetime | None]] = {}

    def _now(self) -> datetime:
        return datetime.now(state.KST)

    # --- helpers -------------------------------------------------------
    def _user_id(self, email: str) -> str | None:
        e = email.strip().lower()
        return DEMO_ACCOUNTS.get(e) or self._accounts.get(_digest(e))

    def _require_school_email(self, email: str) -> str:
        e = email.strip().lower()
        local, _, domain = e.partition("@")
        if not local or len(local) > 64 or domain != "skku.edu" or " " in e:
            raise ApiError(400, "INVALID_EMAIL_DOMAIN", "학교 이메일(@skku.edu)만 사용할 수 있어요.")
        return e

    def _session(self, user_id: str, email: str) -> A.AuthSession:
        now = self._now()
        token = "mock-" + secrets.token_urlsafe(16)
        self._tokens[token] = (user_id, now + TOKEN_TTL)
        user = A.AuthUser(
            userId=user_id,
            email=email,
            role=self.role_of(user_id),
            onboardingDone=state.get(user_id).onboarding_done,
        )
        return A.AuthSession(accessToken=token, expiresAt=_iso(now + TOKEN_TTL), user=user)

    def _verify_code(self, email: str, purpose: str, code: str) -> None:
        key = (_digest(email), purpose)
        rec = self._sent.get(key)
        if rec is None or rec["dead"] or self._now() >= rec["expires"]:
            raise ApiError(400, "CODE_EXPIRED", "인증 코드가 만료되었어요. 다시 요청해 주세요.")
        if code != DEMO_CODE:
            rec["attempts"] += 1
            left = MAX_CODE_ATTEMPTS - rec["attempts"]
            if left <= 0:
                rec["dead"] = True
                raise ApiError(400, "CODE_EXPIRED", "5회 틀려 인증 코드가 무효화되었어요. 다시 요청해 주세요.")
            raise ApiError(400, "CODE_MISMATCH", "인증 코드가 일치하지 않아요.", extra={"remainingAttempts": left})
        del self._sent[key]

    # --- port ----------------------------------------------------------
    def send_code(self, req: A.EmailCodeRequest, client: str | None = None) -> A.EmailCodeResponse:
        email = self._require_school_email(req.email)
        exists = self._user_id(email) is not None
        if req.purpose == "signup" and exists:
            raise ApiError(409, "EMAIL_ALREADY_EXISTS", "이미 가입된 이메일이에요.")
        if req.purpose == "reset" and not exists:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "가입되지 않은 이메일이에요.")
        key, now = (_digest(email), req.purpose), self._now()
        prev = self._sent.get(key)
        if prev and now < prev["resend"]:
            raise ApiError(429, "CODE_RESEND_TOO_SOON", "1분 뒤에 다시 요청해 주세요.", retryable=True)
        rec = {"expires": now + CODE_TTL, "resend": now + RESEND_AFTER, "attempts": 0, "dead": False}
        self._sent[key] = rec
        return A.EmailCodeResponse(
            expiresAt=_iso(rec["expires"]), resendAvailableAt=_iso(rec["resend"]), mockCode=DEMO_CODE, notice=NOTICE
        )

    def signup(self, req: A.SignupRequest, client: str | None = None) -> A.AuthSession:
        email = self._require_school_email(req.email)
        _check_password(req.password, "password")
        if self._user_id(email):
            raise ApiError(409, "EMAIL_ALREADY_EXISTS", "이미 가입된 이메일이에요.")
        self._verify_code(email, "signup", req.code)
        user_id = "new-" + _digest(email)[:10]  # `new-` => starts un-onboarded in fake mode
        self._accounts[_digest(email)] = user_id
        return self._session(user_id, email)

    def login(self, req: A.LoginRequest, client: str | None = None) -> A.AuthSession:
        email = req.email.strip().lower()
        d, now = _digest(email), self._now()
        count, locked_until = self._failures.get(d, (0, None))
        if locked_until and now < locked_until:
            raise ApiError(
                429,
                "LOGIN_LOCKED",
                "로그인이 잠시 제한되었어요.",
                retryable=True,
                extra={"lockedUntil": _iso(locked_until)},
            )
        user_id = self._user_id(email)
        if user_id is None or req.password != DEMO_CODE:  # MOCK: demo code stands in for the password
            count += 1
            until = now + LOCK_FOR if count >= LOCK_AFTER else None
            self._failures[d] = (count, until)
            raise ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 일치하지 않아요.")
        self._failures.pop(d, None)
        return self._session(user_id, email)

    def logout(self, token: str | None) -> None:
        if token:
            self._tokens.pop(token, None)

    def reset_password(self, req: A.PasswordResetRequest, client: str | None = None) -> A.MessageResponse:
        email = self._require_school_email(req.email)
        _check_password(req.newPassword, "newPassword")
        if self._user_id(email) is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "가입되지 않은 이메일이에요.")
        self._verify_code(email, "reset", req.code)
        return A.MessageResponse(message="[MOCK] 비밀번호가 변경되었습니다. (데모에서는 저장되지 않아요)")

    def change_password(self, user_id: str, token: str | None, req: A.PasswordChangeRequest) -> A.MessageResponse:
        _check_password(req.newPassword, "newPassword")
        return A.MessageResponse(message="[MOCK] 비밀번호가 변경되었습니다. (데모에서는 저장되지 않아요)")

    def resolve_token(self, token: str) -> str | None:
        found = self._tokens.get(token)
        if found is None or self._now() >= found[1]:
            return None
        return found[0]

    def role_of(self, user_id: str) -> str:
        return "admin" if user_id in ADMIN_IDS else "student"
