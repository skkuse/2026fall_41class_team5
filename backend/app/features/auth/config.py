"""Auth configuration. Every decision about "who may use the dev header" lives here (fail closed).

CP_ENV        dev | demo | prod         (default dev; anything else => startup error)
CP_AUTH_MODE  session | dev-header      (default session; anything else => startup error)

The X-Dev-User header is honoured ONLY when CP_AUTH_MODE=dev-header AND CP_ENV=dev. Combining dev-header with
demo/prod refuses to start; at request time the header is ignored in every other combination.
"""

import os

ENVS = ("dev", "demo", "prod")
MODES = ("session", "dev-header")
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})
DEFAULT_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000", "http://localhost:8000")


def env() -> str:
    return os.getenv("CP_ENV", "dev")


def auth_mode() -> str:
    return os.getenv("CP_AUTH_MODE", "session")


def validate() -> None:
    """Raise RuntimeError on any unknown or unsafe combination (called at startup)."""
    if env() not in ENVS:
        raise RuntimeError(f"CP_ENV must be one of {ENVS}, got {env()!r}")
    if auth_mode() not in MODES:
        raise RuntimeError(f"CP_AUTH_MODE must be one of {MODES}, got {auth_mode()!r}")
    if auth_mode() == "dev-header" and env() != "dev":
        raise RuntimeError("CP_AUTH_MODE=dev-header is only allowed with CP_ENV=dev (the header is spoofable)")


def header_allowed() -> bool:
    """True only for the explicit local dev mode. Never raises: any doubt means False."""
    return auth_mode() == "dev-header" and env() == "dev"


def effective_mode() -> str:
    return "dev-header" if header_allowed() else "session"


def allowed_origins() -> frozenset[str]:
    extra = [o.strip().rstrip("/") for o in os.getenv("CP_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return frozenset((*DEFAULT_ORIGINS, *extra))


def is_local_host(host: str | None) -> bool:
    return (host or "").split(":")[0].strip("[]") in {h.strip("[]") for h in LOCAL_HOSTS}
