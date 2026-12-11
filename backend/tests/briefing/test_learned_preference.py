"""Learned preferences in Today's Pick (FR-F3-02 relevance, FR-F3-07 view history).

Card views and pins feed the shared preference store (P4: `preference_store.record_event`); its decayed `tag:*`
weights lift or lower notices with the same topic next to the onboarding interests.
"""

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401
from tools.crawl import store  # noqa: E402

from app.features.briefing.real_notices import interest_score  # noqa: E402
from app.features.briefing.repo import BriefingRepository  # noqa: E402
from app.features.briefing.service import Service  # noqa: E402
from app.features.memory import db as memory_db  # noqa: E402
from app.shared import preference_store  # noqa: E402

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).date()
REFERENCE = "도서관 좌석 예약 안내"  # no topic: its score never moves


def _md(offset: int) -> str:
    day = TODAY + timedelta(days=offset)
    return f"{day.month}/{day.day}"


# --- scoring rule -----------------------------------------------------------------------------------------------


def test_without_learned_weights_the_onboarding_score_is_unchanged():
    tags = {"exchange": "title"}
    assert interest_score(tags, ["exchange"]) == interest_score(tags, ["exchange"], {})


def test_a_learned_topic_counts_like_an_onboarding_interest_once_it_is_strong():
    tags = {"exchange": "title"}
    onboarding = interest_score(tags, ["exchange"])
    assert interest_score(tags, ["ai_data"], {"exchange": 0.4}) == pytest.approx(onboarding)
    weak = interest_score(tags, ["ai_data"], {"exchange": 0.2})
    assert interest_score(tags, ["ai_data"]) < weak < onboarding


def test_a_disliked_topic_lowers_the_score_but_never_below_zero():
    tags = {"career": "title"}
    liked = interest_score(tags, ["career"])
    assert 0 <= interest_score(tags, ["career"], {"career": -0.5}) < liked
    assert interest_score(tags, ["career"], {"career": -1.0}) == 0


# --- service: events in, ranking out ----------------------------------------------------------------------------


def _add(db, n, title, body, *, posted=0):
    store.upsert(
        db,
        {
            "source_id": "src_t",
            "url": f"https://real.test/{n}",
            "title": title,
            "posted_at": (TODAY + timedelta(days=posted)).isoformat(),
            "body": body,
            "deadline": None,
            "deadline_certain": 0,
        },
        "n",
    )


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A scholarship-minded user; two exchange notices and a topic-less reference that sits just above them.

    Posted 20 days ago so "새 공지" is not named and the interest reason can show.
    """
    db = store.open_db(tmp_path / "notices.db")
    _add(db, 1, "교환학생 어학연수 참가자 모집", f"신청 마감: {_md(6)}", posted=-20)
    _add(db, 2, "해외 교환 프로그램 설명회 신청", f"신청 마감: {_md(6)}", posted=-20)
    _add(db, 3, "교내 근로 장학생 모집", f"신청 마감: {_md(6)}", posted=-20)
    _add(db, 4, REFERENCE, f"신청 마감: {_md(4)}", posted=-20)
    db.close()
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    monkeypatch.setenv("CP_DB", str(tmp_path / "mem.db"))
    monkeypatch.delenv("CP_BRIEFING_LEARN", raising=False)
    memory_db.reset()
    c = memory_db.conn()
    c.execute(
        "INSERT OR REPLACE INTO users(user_id,onboarding_done,department,interests) VALUES(?,1,?,?)",
        ("learner", "소프트웨어학과", json.dumps(["scholarship"])),
    )
    c.commit()
    yield Service(BriefingRepository(tmp_path / "briefing.db"))
    memory_db.reset()


def _card(service, title):
    return next(c for c in service.today("learner").briefings if c.title == title)


def _rank(service, title):
    return [c.title for c in service.today("learner").briefings].index(title)


def _above_reference(service, title) -> bool:
    titles = [c.title for c in service.today("learner").briefings]
    return titles.index(title) < titles.index(REFERENCE)


def _tag_weight(tag):
    return preference_store.weights("learner", TODAY).get(f"tag:{tag}", 0.0)


def test_pinning_a_notice_lifts_other_notices_on_the_same_topic(world):
    assert not _above_reference(world, "해외 교환 프로그램 설명회 신청")
    world.pin("learner", _card(world, "교환학생 어학연수 참가자 모집").briefingId, True)
    assert _tag_weight("exchange") == pytest.approx(0.3)
    assert _above_reference(world, "해외 교환 프로그램 설명회 신청")
    assert "최근 관심: 교환·어학" in _card(world, "해외 교환 프로그램 설명회 신청").reason


def test_viewing_records_one_open_event_per_notice(world):
    card = _card(world, "교환학생 어학연수 참가자 모집")
    world.view("learner", card.briefingId)
    world.view("learner", card.briefingId)
    assert _tag_weight("exchange") == pytest.approx(0.1)


def test_the_viewed_card_itself_still_drops_next_time(world):
    card = _card(world, "교내 근로 장학생 모집")
    before = _rank(world, card.title)
    world.view("learner", card.briefingId)
    assert _rank(world, card.title) > before


def test_learning_can_be_switched_off(world, monkeypatch):
    monkeypatch.setenv("CP_BRIEFING_LEARN", "0")
    before = [c.title for c in world.today("learner").briefings]
    world.pin("learner", _card(world, "교환학생 어학연수 참가자 모집").briefingId, True)
    world.pin("learner", _card(world, "교환학생 어학연수 참가자 모집").briefingId, False)
    assert _tag_weight("exchange") == 0.0
    assert [c.title for c in world.today("learner").briefings] == before


def test_ignored_weights_when_learning_is_off(world, monkeypatch):
    preference_store.record_event("learner", 1, "participate", None, ["exchange"], TODAY)
    assert _above_reference(world, "해외 교환 프로그램 설명회 신청")
    monkeypatch.setenv("CP_BRIEFING_LEARN", "0")
    assert not _above_reference(world, "해외 교환 프로그램 설명회 신청")


def test_activity_feedback_reaches_todays_pick(world):
    """F4 feedback on an activity tag (P4) changes the notice ranking too: one shared preference memory."""
    assert not _above_reference(world, "해외 교환 프로그램 설명회 신청")
    preference_store.record_event("learner", 101, "save", None, ["exchange"], TODAY)
    assert _above_reference(world, "해외 교환 프로그램 설명회 신청")


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database is locked"),
        RuntimeError("server closed the connection"),  # CP_DB_BACKEND=postgres raises driver errors
        ValueError("unknown event"),  # preference.yaml edited
    ],
)
def test_a_failing_preference_store_never_breaks_view_pin_or_today(world, monkeypatch, error):
    def broken(*_args, **_kwargs):
        raise error

    card = _card(world, "교환학생 어학연수 참가자 모집")
    monkeypatch.setattr(preference_store, "record_event", broken)
    monkeypatch.setattr(preference_store, "weights", broken)
    world.view("learner", card.briefingId)
    assert world.pin("learner", card.briefingId, True).isPinned
    assert world.today("learner").briefings[0].briefingId == card.briefingId


def test_chat_pins_are_not_learned(world):
    """A chat pin is the user's own question, not a notice: viewing or pinning it teaches nothing."""
    world.repo.insert_notice(9001, "교환학생 신청 마감 정보", "Ask Campus 답변에서 고정한 마감 정보예요.", None, False)
    world.repo.set_interaction("learner", 9001, pinned=True)
    world.view("learner", 9001)
    world.pin("learner", 9001, True)
    assert _tag_weight("exchange") == 0.0
