"""Shared data-access seams for cross-feature entities."""

from .preferences import PreferenceStore, preference_store
from .profile import AcademicProfile, profile_store

__all__ = ["AcademicProfile", "PreferenceStore", "profile_store", "preference_store"]
