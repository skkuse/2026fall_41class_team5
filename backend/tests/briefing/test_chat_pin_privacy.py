"""A deadline pinned from Ask Campus is the asker's own card: its title is their question (personalization isolation)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401

from app.errors import ApiError  # noqa: E402
from app.fakes import state  # noqa: E402
from app.features.briefing.repo import BriefingRepository  # noqa: E402
from app.features.briefing.service import Service  # noqa: E402

QUESTION_A = "휴학 신청 마감이 언제야?"
QUESTION_B = "장학금 서류 언제까지 내?"


@pytest.fixture
def service(tmp_path):
    state.reset()
    yield Service(BriefingRepository(tmp_path / "briefing.db"))
    state.reset()


def _ask(user_id: str, chat_id: int, question: str) -> None:
    state.get(user_id).chats[chat_id] = {"question": question, "sources": [], "deadline": "2099-03-02"}


def _titles(service, user_id):
    """Every candidate the user's Today's Pick may rank (not only the top 10, which could hide a leak)."""
    return [row["title"] for row in service.repo.notices(user_id)]


def test_a_chat_pin_is_shown_only_to_its_owner(service):
    _ask("alice", 1, QUESTION_A)
    service.pin_from_chat("alice", 1)
    assert QUESTION_A in _titles(service, "alice")
    assert QUESTION_A not in _titles(service, "bob")


def test_a_chat_pin_written_by_the_chat_service_is_private_too(service):
    """Real Ask Campus (P3 `pin_to_briefing`) writes the same table directly."""
    service.repo.insert_notice(5608, QUESTION_A, "Ask Campus 답변에서 고정한 마감 정보예요.", None, False)
    service.repo.set_interaction("alice", 5608, pinned=True)
    assert QUESTION_A in _titles(service, "alice")
    assert QUESTION_A not in _titles(service, "bob")


def test_a_server_restart_never_hands_one_users_pin_to_another(service):
    _ask("alice", 1, QUESTION_A)
    first = service.pin_from_chat("alice", 1).briefingId
    state.reset()  # restart: the in-memory id counter starts again
    _ask("bob", 1, QUESTION_B)
    second = service.pin_from_chat("bob", 1).briefingId
    assert second != first
    assert QUESTION_A in _titles(service, "alice") and QUESTION_B not in _titles(service, "alice")
    assert QUESTION_B in _titles(service, "bob") and QUESTION_A not in _titles(service, "bob")


def test_an_unpinned_chat_card_stays_with_its_owner(service):
    _ask("alice", 1, QUESTION_A)
    card = service.pin_from_chat("alice", 1).briefingId
    service.pin("alice", card, False)
    assert QUESTION_A in _titles(service, "alice")
    assert QUESTION_A not in _titles(service, "bob")


def test_another_user_cannot_open_or_pin_it_by_id(service):
    _ask("alice", 1, QUESTION_A)
    card = service.pin_from_chat("alice", 1).briefingId
    for action in (lambda: service.view("bob", card), lambda: service.pin("bob", card, True)):
        with pytest.raises(ApiError) as err:
            action()
        assert err.value.code == "NOT_FOUND"
    assert QUESTION_A not in _titles(service, "bob")
