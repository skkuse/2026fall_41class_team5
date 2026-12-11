"""Auth contract. Source: SDD 6.8 (Tables 6.6-6.11). `mock` is True only for the dev-header FakeAuthService."""

from typing import Annotated, Literal

from pydantic import Field

from .common import ApiModel

Password = Annotated[str, Field(min_length=8, max_length=20)]


class EmailCodeRequest(ApiModel):
    email: str
    purpose: Literal["signup", "reset"]


class EmailCodeResponse(ApiModel):
    expiresAt: str
    resendAvailableAt: str
    mock: bool = True  # True: Fake (no mail, fixed code shown in the UI). Real service: False, no code in the response
    mockCode: str | None = None
    notice: str


class SignupRequest(ApiModel):
    email: str
    code: str
    password: Password


class LoginRequest(ApiModel):
    email: str
    password: str  # Fake: the demo code is accepted. Real: scrypt-verified, never stored in plaintext
    deviceInfo: str | None = None


class AuthUser(ApiModel):
    userId: str
    email: str
    role: Literal["student", "admin"]
    onboardingDone: bool


class AuthSession(ApiModel):
    accessToken: str
    expiresAt: str
    user: AuthUser
    mock: bool = True


class PasswordResetRequest(ApiModel):
    email: str
    code: str
    newPassword: Password


class MessageResponse(ApiModel):
    message: str


class PasswordChangeRequest(ApiModel):
    currentPassword: str
    newPassword: Password
