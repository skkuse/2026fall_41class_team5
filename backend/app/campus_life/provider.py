"""Replaceable academic integration seam. The beta provider never contacts SKKU."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

KST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class AcademicEvent:
    event_id: str
    user_id: str
    event_type: str
    title: str
    description: str
    start_at: datetime
    due_at: datetime | None
    source: str
    external_id: str | None
    priority: str
    visibility: str
    provenance: str


class AcademicIntegrationProvider(Protocol):
    def events(self, user_id: str) -> list[AcademicEvent]: ...


class MockProvider:
    """Synthetic data with stable IDs so deduplication can be demonstrated."""

    def events(self, user_id: str) -> list[AcademicEvent]:
        # Synthetic events are anchored to the current KST day so the demo never goes stale.
        today = datetime.now(KST).replace(hour=9, minute=0, second=0, microsecond=0)
        return [
            AcademicEvent(
                event_id="academic:algorithms:assignment-3",
                user_id=user_id,
                event_type="assignment_due",
                title="알고리즘 과제 3",
                description="합성 데모 과제 데이터",
                start_at=today - timedelta(days=2),
                due_at=today.replace(hour=23, minute=59),
                source="mock-academic",
                external_id="assignment-3",
                priority="high",
                visibility="private",
                provenance="synthetic",
            ),
            AcademicEvent(
                event_id="academic:algorithms:assignment-3-duplicate",
                user_id=user_id,
                event_type="assignment_due",
                title="알고리즘 과제 3",
                description="중복 입력 시나리오",
                start_at=today - timedelta(days=2),
                due_at=today.replace(hour=23, minute=59),
                source="mock-calendar",
                external_id="assignment-3",
                priority="high",
                visibility="private",
                provenance="synthetic",
            ),
            AcademicEvent(
                event_id="academic:algorithms:exam-1",
                user_id=user_id,
                event_type="exam",
                title="알고리즘 중간고사",
                description="합성 데모 시험 데이터",
                start_at=today + timedelta(days=2),
                due_at=today + timedelta(days=2, hours=2),
                source="mock-academic",
                external_id="exam-1",
                priority="high",
                visibility="private",
                provenance="synthetic",
            ),
            AcademicEvent(
                event_id="academic:calendar:semester-end",
                user_id=user_id,
                event_type="academic_calendar",
                title="학기 종강",
                description="합성 데모 학사 일정",
                start_at=today + timedelta(days=20),
                due_at=None,
                source="mock-academic",
                external_id="semester-end",
                priority="normal",
                visibility="private",
                provenance="synthetic",
            ),
        ]
