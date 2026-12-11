"""Real AuthService: accounts, email codes, 30-day sessions, throttling. Same contract as FakeAuthService."""

import secrets
from datetime import datetime, timedelta

from app import services
from app.contracts import auth as A
from app.contracts.common import FieldError
from app.errors import ApiError
from app.fakes.state import KST

from . import security as sec
from .mailer import EmailSender, MailUnavailable, OutboxSender, build_sender
from .store import AuthStore, get_store

CODE_TTL = timedelta(minutes=5)
RESEND_AFTER = timedelta(minutes=1)
TOKEN_TTL = timedelta(days=30)
MAX_CODE_ATTEMPTS = 5
LOCK_AFTER, LOCK_FOR = 5, timedelta(minutes=10)  # FR-COM-04
IP_LOGIN_FAILS = 20  # per client address per lock window, across all emails
IP_CODE_SENDS, IP_CODE_WINDOW = 20, timedelta(hours=1)


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def _validation(field: str, message: str) -> ApiError:
    return ApiError(
        400, "VALIDATION_ERROR", "입력값을 확인해 주세요.", fields=[FieldError(field=field, message=message)]
    )


class Service:
    def __init__(self, sender: EmailSender | None = None, store: AuthStore | None = None) -> None:
        self._sender = sender or build_sender()
        self._store = store or get_store()
        self._secret = self._store.secret()
        self._dummy_hash: str | None = None

    # --- clock / keys ---------------------------------------------------------------------------
    def _now(self) -> datetime:
        return datetime.now(KST)

    def _ts(self) -> int:
        return int(self._now().timestamp())

    def _ek(self, email: str) -> str:
        return sec.keyed(self._secret, "email", email)

    @staticmethod
    def _normalize(email: str) -> str:
        e = email.strip().lower()
        local, _, domain = e.partition("@")
        if not local or len(local) > 64 or domain != "skku.edu" or any(c.isspace() for c in e):
            raise ApiError(400, "INVALID_EMAIL_DOMAIN", "학교 이메일(@skku.edu)만 사용할 수 있어요.")
        return e

    def _user_by_email(self, email: str):
        return self._store.conn.execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()

    # --- throttling -------------------------------------------------------------------------------
    def _locked_until(self, key: str) -> int | None:
        row = self._store.conn.execute("SELECT * FROM auth_throttle WHERE key=?", (key,)).fetchone()
        if row is None:
            return None
        now = self._ts()
        if row["locked_until"] and now < row["locked_until"]:
            return row["locked_until"]
        if row["locked_until"]:  # lock elapsed: start over
            self._store.conn.execute("DELETE FROM auth_throttle WHERE key=?", (key,))
        return None

    def _fail(self, key: str, limit: int) -> None:
        now = self._ts()
        row = self._store.conn.execute("SELECT count FROM auth_throttle WHERE key=?", (key,)).fetchone()
        count = (row["count"] if row else 0) + 1
        until = now + int(LOCK_FOR.total_seconds()) if count >= limit else None
        self._store.conn.execute(
            "INSERT INTO auth_throttle (key, count, window_start, locked_until) VALUES (?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET count=excluded.count, locked_until=excluded.locked_until",
            (key, count, now, until),
        )

    def _clear(self, key: str) -> None:
        self._store.conn.execute("DELETE FROM auth_throttle WHERE key=?", (key,))

    def _locked_error(self, until: int) -> ApiError:
        stamp = _iso(datetime.fromtimestamp(until, KST))
        return ApiError(
            429, "LOGIN_LOCKED", "로그인이 잠시 제한되었어요.", retryable=True, extra={"lockedUntil": stamp}
        )

    # --- sessions ---------------------------------------------------------------------------------
    def _onboarded(self, user_id: str) -> bool:
        return bool(services.get("profile").me(user_id).onboardingDone)

    def _session(self, user, device: str | None) -> A.AuthSession:
        token, now = sec.new_token(), self._now()
        expires = now + TOKEN_TTL
        self._store.conn.execute(
            "INSERT INTO auth_sessions (token_hash, user_id, device, created_at, expires_at) VALUES (?,?,?,?,?)",
            (
                sec.token_hash(token),
                user["user_id"],
                (device or "")[:200] or None,
                int(now.timestamp()),
                int(expires.timestamp()),
            ),
        )
        self._store.conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (int(now.timestamp()) - 86400,))
        self._store.conn.commit()
        info = A.AuthUser(
            userId=user["user_id"],
            email=user["email"],
            role=user["role"],
            onboardingDone=self._onboarded(user["user_id"]),
        )
        return A.AuthSession(accessToken=token, expiresAt=_iso(expires), user=info, mock=False)

    def _revoke_user_sessions(self, user_id: str, keep_hash: str | None = None) -> None:
        self._store.conn.execute(
            "UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL AND token_hash IS NOT ?",
            (self._ts(), user_id, keep_hash),
        )

    # --- email codes ------------------------------------------------------------------------------
    def _verify_code(self, email: str, purpose: str, code: str) -> None:
        key = (self._ek(email), purpose)
        rec = self._store.conn.execute("SELECT * FROM auth_codes WHERE email_key=? AND purpose=?", key).fetchone()
        if rec is None or rec["dead"] or self._ts() >= rec["expires_at"]:
            raise ApiError(400, "CODE_EXPIRED", "인증 코드가 만료되었어요. 다시 요청해 주세요.")
        if not sec.same(rec["code_hash"], sec.keyed(self._secret, "code", *key, code)):
            attempts = rec["attempts"] + 1
            dead = int(attempts >= MAX_CODE_ATTEMPTS)
            self._store.conn.execute(
                "UPDATE auth_codes SET attempts=?, dead=? WHERE email_key=? AND purpose=?", (attempts, dead, *key)
            )
            self._store.conn.commit()
            if dead:
                raise ApiError(400, "CODE_EXPIRED", "5회 틀려 인증 코드가 무효화되었어요. 다시 요청해 주세요.")
            raise ApiError(
                400,
                "CODE_MISMATCH",
                "인증 코드가 일치하지 않아요.",
                extra={"remainingAttempts": MAX_CODE_ATTEMPTS - attempts},
            )
        self._store.conn.execute("DELETE FROM auth_codes WHERE email_key=? AND purpose=?", key)

    def send_code(self, req: A.EmailCodeRequest, client: str | None = None) -> A.EmailCodeResponse:
        email = self._normalize(req.email)
        with self._store.lock:
            exists = self._user_by_email(email) is not None
            if req.purpose == "signup" and exists:
                raise ApiError(409, "EMAIL_ALREADY_EXISTS", "이미 가입된 이메일이에요.")
            if req.purpose == "reset" and not exists:
                raise ApiError(404, "ACCOUNT_NOT_FOUND", "가입되지 않은 이메일이에요.")
            self._limit_sends(client)
            key, now = (self._ek(email), req.purpose), self._now()
            prev = self._store.conn.execute(
                "SELECT resend_at FROM auth_codes WHERE email_key=? AND purpose=?", key
            ).fetchone()
            if prev and now.timestamp() < prev["resend_at"]:
                raise ApiError(429, "CODE_RESEND_TOO_SOON", "1분 뒤에 다시 요청해 주세요.", retryable=True)
            code, expires, resend = sec.new_code(), now + CODE_TTL, now + RESEND_AFTER
            self._store.conn.execute(
                "INSERT OR REPLACE INTO auth_codes (email_key, purpose, code_hash, expires_at, resend_at, attempts, dead) "
                "VALUES (?,?,?,?,?,0,0)",
                (*key, sec.keyed(self._secret, "code", *key, code), int(expires.timestamp()), int(resend.timestamp())),
            )
            try:
                self._sender.send(email, "[Campus Pilot] 인증 코드", self._mail_body(code, req.purpose))
            except (MailUnavailable, OSError) as exc:
                self._store.conn.rollback()
                raise ApiError(
                    503, "MAIL_UNAVAILABLE", "인증 메일을 보낼 수 없어요. 잠시 후 다시 시도해 주세요.", retryable=True
                ) from exc
            self._store.conn.commit()
        return A.EmailCodeResponse(
            expiresAt=_iso(expires),
            resendAvailableAt=_iso(resend),
            mock=False,
            mockCode=None,
            notice=self._notice(),
        )

    def _notice(self) -> str:
        if isinstance(self._sender, OutboxSender):
            return "인증 코드를 보냈어요. (개발용: 메일 대신 backend/.outbox 폴더의 파일로 저장돼요)"
        return "인증 코드를 메일로 보냈어요."

    @staticmethod
    def _mail_body(code: str, purpose: str) -> str:
        what = "회원가입" if purpose == "signup" else "비밀번호 재설정"
        return f"Campus Pilot {what} 인증 코드: {code}\n이 코드는 5분 동안만 유효해요. 본인이 요청하지 않았다면 무시해 주세요."

    def _limit_sends(self, client: str | None) -> None:
        key = f"cs:{client or '-'}"
        row = self._store.conn.execute("SELECT * FROM auth_throttle WHERE key=?", (key,)).fetchone()
        now = self._ts()
        if row and now - row["window_start"] < IP_CODE_WINDOW.total_seconds():
            if row["count"] >= IP_CODE_SENDS:
                raise ApiError(
                    429, "CODE_RESEND_TOO_SOON", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.", retryable=True
                )
            self._store.conn.execute("UPDATE auth_throttle SET count=count+1 WHERE key=?", (key,))
        else:
            self._store.conn.execute(
                "INSERT OR REPLACE INTO auth_throttle (key, count, window_start, locked_until) VALUES (?,1,?,NULL)",
                (key, now),
            )

    # --- port -------------------------------------------------------------------------------------
    def signup(self, req: A.SignupRequest, client: str | None = None) -> A.AuthSession:
        email = self._normalize(req.email)
        if sec.password_problem(req.password):
            raise _validation("password", "영문·숫자·특수문자를 모두 포함해야 해요.")
        with self._store.lock:
            if self._user_by_email(email):
                raise ApiError(409, "EMAIL_ALREADY_EXISTS", "이미 가입된 이메일이에요.")
            try:
                self._verify_code(email, "signup", req.code)
            finally:
                self._store.conn.commit()
            user_id = "new-" + secrets.token_hex(10)  # opaque; `new-` keeps Fake-mode features un-onboarded
            self._store.conn.execute(
                "INSERT INTO auth_users (user_id, email, pw_hash, role, created_at) VALUES (?,?,?,'student',?)",
                (user_id, email, sec.hash_password(req.password), self._ts()),
            )
            return self._session(self._user_by_email(email), None)

    def login(self, req: A.LoginRequest, client: str | None = None) -> A.AuthSession:
        email = req.email.strip().lower()
        ek, ipk = f"le:{self._ek(email)}", f"li:{client or '-'}"
        with self._store.lock:
            until = self._locked_until(ek) or self._locked_until(ipk)
            self._store.conn.commit()
            if until:
                raise self._locked_error(until)
            user = self._user_by_email(email)
            if user is None:  # equalise timing so unknown emails are not distinguishable
                self._dummy_hash = self._dummy_hash or sec.hash_password(secrets.token_hex(8))
                sec.verify_password(req.password, self._dummy_hash)
                ok = False
            else:
                ok = sec.verify_password(req.password, user["pw_hash"])
            if not ok:
                self._fail(ek, LOCK_AFTER)
                self._fail(ipk, IP_LOGIN_FAILS)
                self._store.conn.commit()
                raise ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 일치하지 않아요.")
            self._clear(ek)
            return self._session(user, req.deviceInfo)

    def logout(self, token: str | None) -> None:
        if token:
            with self._store.lock:
                self._store.conn.execute(
                    "UPDATE auth_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                    (self._ts(), sec.token_hash(token)),
                )
                self._store.conn.commit()

    def reset_password(self, req: A.PasswordResetRequest, client: str | None = None) -> A.MessageResponse:
        email = self._normalize(req.email)
        if sec.password_problem(req.newPassword):
            raise _validation("newPassword", "영문·숫자·특수문자를 모두 포함해야 해요.")
        with self._store.lock:
            user = self._user_by_email(email)
            if user is None:
                raise ApiError(404, "ACCOUNT_NOT_FOUND", "가입되지 않은 이메일이에요.")
            try:
                self._verify_code(email, "reset", req.code)
            finally:
                self._store.conn.commit()
            self._store.conn.execute(
                "UPDATE auth_users SET pw_hash=? WHERE user_id=?", (sec.hash_password(req.newPassword), user["user_id"])
            )
            self._revoke_user_sessions(user["user_id"])
            self._clear(f"le:{self._ek(email)}")
            self._store.conn.commit()
        return A.MessageResponse(message="비밀번호가 변경되었습니다.")

    def change_password(self, user_id: str, token: str | None, req: A.PasswordChangeRequest) -> A.MessageResponse:
        if sec.password_problem(req.newPassword):
            raise _validation("newPassword", "영문·숫자·특수문자를 모두 포함해야 해요.")
        key = f"pc:{user_id}"
        with self._store.lock:
            if until := self._locked_until(key):
                raise self._locked_error(until)
            user = self._store.conn.execute("SELECT * FROM auth_users WHERE user_id=?", (user_id,)).fetchone()
            if user is None or not sec.verify_password(req.currentPassword, user["pw_hash"]):
                self._fail(key, LOCK_AFTER)
                self._store.conn.commit()
                raise _validation("currentPassword", "현재 비밀번호가 일치하지 않아요.")
            self._clear(key)
            self._store.conn.execute(
                "UPDATE auth_users SET pw_hash=? WHERE user_id=?", (sec.hash_password(req.newPassword), user_id)
            )
            self._revoke_user_sessions(user_id, keep_hash=sec.token_hash(token) if token else None)
            self._store.conn.commit()
        return A.MessageResponse(message="비밀번호가 변경되었습니다.")

    def resolve_token(self, token: str) -> str | None:
        with self._store.lock:
            row = self._store.conn.execute(
                "SELECT user_id FROM auth_sessions WHERE token_hash=? AND revoked_at IS NULL AND expires_at > ?",
                (sec.token_hash(token), self._ts()),
            ).fetchone()
        return row["user_id"] if row else None

    def role_of(self, user_id: str) -> str:
        with self._store.lock:
            row = self._store.conn.execute("SELECT role FROM auth_users WHERE user_id=?", (user_id,)).fetchone()
        return row["role"] if row else "student"

    def set_role(self, email: str, role: str) -> None:
        """Operator action (scripts/auth_admin.py): roles live only in this table, never in a header or token."""
        if role not in ("student", "admin"):
            raise ValueError(role)
        with self._store.lock:
            cur = self._store.conn.execute("UPDATE auth_users SET role=? WHERE email=?", (role, email.strip().lower()))
            self._store.conn.commit()
        if cur.rowcount == 0:
            raise LookupError("no such account")
