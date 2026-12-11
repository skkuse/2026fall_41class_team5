from datetime import datetime

from app.campus_life.provider import AcademicEvent, AcademicIntegrationProvider, MockProvider


def _accepts_provider(provider: AcademicIntegrationProvider) -> list[AcademicEvent]:
    return provider.events("synthetic-user-a")


def test_mock_provider_satisfies_synthetic_event_contract() -> None:
    events = _accepts_provider(MockProvider())

    assert events
    assert all(isinstance(event, AcademicEvent) for event in events)
    assert all(event.user_id == "synthetic-user-a" for event in events)
    assert all(event.provenance == "synthetic" for event in events)
    assert all(event.visibility == "private" for event in events)
    assert all(isinstance(event.start_at, datetime) and event.start_at.tzinfo for event in events)
    assert len({event.event_id for event in events}) == len(events)


def test_mock_provider_is_user_scoped_and_deterministic() -> None:
    provider = MockProvider()
    first = provider.events("synthetic-user-a")
    second = provider.events("synthetic-user-a")
    other = provider.events("synthetic-user-b")

    assert first == second
    assert {event.user_id for event in other} == {"synthetic-user-b"}
    assert {event.event_id for event in first} == {event.event_id for event in other}
