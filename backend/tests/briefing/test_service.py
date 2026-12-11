from datetime import date, timedelta

from _isolation import _no_private_notices  # noqa: E402,F401

from app.features.briefing.repo import BriefingRepository
from app.features.briefing.service import Service


def test_real_service_isolates_pins_and_requires_onboarding(tmp_path):
    service = Service(BriefingRepository(tmp_path / "briefing.db"))
    try:
        service.today("new-student")
    except Exception as exc:
        assert getattr(exc, "code", None) == "ONBOARDING_REQUIRED"
    else:
        raise AssertionError("onboarding guard did not run")

    service.pin("alice", 5501, True)
    assert service.today("alice").briefings[0].isPinned
    assert not service.today("bob").briefings[0].isPinned


def test_repository_expired_pin_is_rejected(tmp_path):
    repo = BriefingRepository(tmp_path / "briefing.db")
    repo.insert_notice(9999, "Expired", "Expired", date.today() - timedelta(days=1), True)
    repo.set_interaction("demo-user", 9999, pinned=False)  # the user's own (chat) card
    service = Service(repo)
    try:
        service.pin("demo-user", 9999, True)
    except Exception as exc:
        assert getattr(exc, "code", None) == "DEADLINE_PASSED"
    else:
        raise AssertionError("expired pin did not fail")


def test_demo_deadlines_follow_today_not_the_seed_day(tmp_path, monkeypatch):
    """Issue #1: a demo DB seeded on rehearsal day keeps the same D-days on presentation day."""
    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-03")
    Service(BriefingRepository(tmp_path / "briefing.db")).today("demo-user")  # seeds the DB

    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-10")
    service = Service(BriefingRepository(tmp_path / "briefing.db"))
    today = service.today("demo-user")
    card = next(c for c in today.briefings if c.briefingId == 5501)
    assert today.briefDate == "2026-12-10"
    assert (card.deadline, card.dday, card.deadlineCertain) == ("2026-12-13", 3, True)
    assert service.pin("demo-user", 5501, True).alertOffsets == ["D-3", "D-1"]


def test_uncertain_demo_deadline_has_no_dday_or_alert(tmp_path):
    service = Service(BriefingRepository(tmp_path / "briefing.db"))
    card = next(c for c in service.today("demo-user").briefings if c.briefingId == 5503)
    assert card.deadline is not None and card.deadlineCertain is False and card.dday is None
    assert "마감 D-" not in card.reason
    assert service.pin("demo-user", 5503, True).alertOffsets == []


def test_fake_and_real_agree_on_pin_alerts_for_uncertain_deadlines(tmp_path):
    from app.fakes.briefing import FakeBriefingService

    real = Service(BriefingRepository(tmp_path / "briefing.db"))
    fake = FakeBriefingService()
    for briefing_id in (5501, 5503, 5505):
        assert (
            real.pin("demo-user", briefing_id, True).alertOffsets
            == fake.pin("demo-user", briefing_id, True).alertOffsets
        )
