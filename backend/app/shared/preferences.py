"""Stable cross-feature interface for the canonical real preference store.

Implementation remains in ``features.memory.preferences`` for compatibility;
all callers can migrate to this seam without changing contracts.
"""

from app.features.memory import preferences as _legacy


class PreferenceStore:
    # Resolve implementation functions at call time: tests and the demo may
    # patch the compatibility module's YAML/config loader without bypassing
    # the shared boundary.
    @staticmethod
    def config() -> dict:
        return _legacy.config()

    @staticmethod
    def weights(*args, **kwargs):
        return _legacy.weights(*args, **kwargs)

    @staticmethod
    def record_event(*args, **kwargs):
        return _legacy.record_event(*args, **kwargs)

    @staticmethod
    def sync_onboarding(*args, **kwargs):
        return _legacy.sync_onboarding(*args, **kwargs)

    @staticmethod
    def init_onboarding(*args, **kwargs):
        return _legacy.init_onboarding(*args, **kwargs)

    @staticmethod
    def sync_divisions(*args, **kwargs):
        return _legacy.sync_divisions(*args, **kwargs)

    @staticmethod
    def init_divisions(*args, **kwargs):
        return _legacy.init_divisions(*args, **kwargs)

    @staticmethod
    def reset(*args, **kwargs):
        return _legacy.reset(*args, **kwargs)


preference_store = PreferenceStore()
