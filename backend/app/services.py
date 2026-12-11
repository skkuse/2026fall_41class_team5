"""Service registry: per-feature switch between Fake and real.

CP_MODE=fake            default for every feature
CP_<FEATURE>_MODE=real  e.g. CP_TIMETABLE_MODE=real -> app.features.timetable.service.Service
"""

import importlib
import os
from functools import lru_cache

FEATURES = ("profile", "briefing", "guide", "chat", "activity", "timetable", "auth", "notification", "admin")
_FAKE_CLASS = {
    "profile": "FakeProfileService",
    "briefing": "FakeBriefingService",
    "guide": "FakeGuideService",
    "chat": "FakeChatService",
    "activity": "FakeActivityService",
    "timetable": "FakeTimetableService",
    "auth": "FakeAuthService",
    "notification": "FakeNotificationService",
    "admin": "FakeAdminService",
}


# DG-2: auth/notification/admin exist only as MOCK. The global CP_MODE=real must not select a
# non-existent real implementation; only an explicit CP_<FEATURE>_MODE can (and will fail loudly).
MOCK_ONLY = ("auth", "notification", "admin")


def mode(feature: str) -> str:
    if feature == "auth":  # not fake|real: CP_AUTH_MODE is session|dev-header (see app/features/auth/config.py)
        from app.features.auth import config

        return "fake" if config.header_allowed() else "real"
    global_mode = None if feature in MOCK_ONLY else os.getenv("CP_MODE")
    value = os.getenv(f"CP_{feature.upper()}_MODE") or global_mode or "fake"
    if value not in ("fake", "real"):
        raise RuntimeError(f"Invalid mode for {feature}: {value!r} (use fake|real)")
    return value


def modes() -> dict[str, str]:
    return {f: mode(f) for f in FEATURES}


@lru_cache(maxsize=None)
def _build(feature: str, selected: str):
    if selected == "fake":
        module = importlib.import_module(f"app.fakes.{feature}")
        return getattr(module, _FAKE_CLASS[feature])()
    try:
        module = importlib.import_module(f"app.features.{feature}.service")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"CP_{feature.upper()}_MODE=real but app/features/{feature}/service.py has no `Service` yet"
        ) from exc
    return module.Service()


def get(feature: str):
    return _build(feature, mode(feature))


def reset_cache() -> None:
    _build.cache_clear()
