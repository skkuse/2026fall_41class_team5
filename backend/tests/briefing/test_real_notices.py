"""Today's Pick with real (crawled) notices from a synthetic notices.db fixture. No network, no private data."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401
from tools.crawl import store  # noqa: E402

from app.features.briefing.repo import BriefingRepository  # noqa: E402
from app.features.briefing.service import Service  # noqa: E402
from app.features.memory import db as memory_db  # noqa: E402

KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).date()


def _d(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def _md(offset: int) -> str:
    """ "M/D" as written in notice text."""
    day = TODAY + timedelta(days=offset)
    return f"{day.month}/{day.day}"


def _dotted(offset: int) -> str:
    """ "M.DD(요일)" as in real SKKU titles."""
    day = TODAY + timedelta(days=offset)
    return f"{day.month}.{day.day:02d}({'월화수목금토일'[day.weekday()]})"


def _add(db, n, title, *, deadline=None, certain=0, body=None, posted=0, url=None):
    store.upsert(
        db,
        {
            "source_id": "src_t",
            "url": url or f"https://real.test/{n}",
            "title": title,
            "posted_at": _d(posted),
            "body": body,
            "deadline": deadline,
            "deadline_certain": certain,
        },
        "n",
    )


@pytest.fixture
def notices_db(tmp_path, monkeypatch):
    db = store.open_db(tmp_path / "notices.db")
    # The stored deadline columns mimic the crawler; Today's Pick re-reads the date from title/body text.
    _add(
        db,
        1,
        "인공지능 데이터 해커톤 참가자 모집",
        deadline=_d(5),
        certain=1,
        body=f"AI 머신러닝 경진대회 안내. 신청 마감: {_md(5)}",
    )
    _add(
        db, 2, "2027학년도 교내 장학금 신청 안내", deadline=_d(5), certain=1, body=f"장학 신청 방법. {_md(5)}까지 접수"
    )
    _add(db, 3, "지난 행사 안내", deadline=_d(-2), certain=1, body=f"신청 마감: {_md(-2)}", posted=-10)
    _add(db, 4, "소프트웨어학과 졸업요건 안내", deadline=None, body=None)
    _add(db, 5, "불확실한 마감 공지", deadline=_d(9), certain=0, body=f"운영 기간 {_md(1)}~{_md(9)} 예정")
    _add(
        db,
        6,
        "2027학년도 1학기 국가장학금 신청",
        url="https://demo.skku.edu/notice/5501",  # same URL as the demo seed (#5: demo seeds use demo.skku.edu)
        deadline=_d(3),
        certain=1,
        body=f"신청 마감: {_md(3)}",
    )
    db.close()
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    return tmp_path / "notices.db"


def _profile(monkeypatch, tmp_path, user, interests, department="소프트웨어학과"):
    monkeypatch.setenv("CP_DB", str(tmp_path / "mem.db"))
    memory_db.reset()
    c = memory_db.conn()
    c.execute(
        "INSERT OR REPLACE INTO users(user_id,onboarding_done,department,interests) VALUES(?,1,?,?)",
        (user, department, __import__("json").dumps(interests)),
    )
    c.commit()


def _service(tmp_path):
    return Service(BriefingRepository(tmp_path / "briefing.db"))


def _by_title(cards):
    return {c.title: c for c in cards}


def _pinned_card(service, title, user="demo-user"):
    """Pin a real notice by title so it is listed first whatever its rank, then return its card and pin response."""
    from app.features.notices import NoticeStore

    notice = next(n for n in NoticeStore().recent(200) if n.title == title)
    pinned = service.pin(user, notice.briefing_id, True)
    return service.today(user).briefings[0], pinned


def test_without_notices_db_only_synthetic_labelled(tmp_path):
    cards = _service(tmp_path).today("demo-user").briefings
    assert cards and all("synthetic" in c.reason for c in cards)
    assert not any("real:" in c.reason for c in cards)


def test_real_rows_appended_with_label_url_and_dates(tmp_path, notices_db):
    cards = _by_title(_service(tmp_path).today("demo-user").briefings)
    card = cards["인공지능 데이터 해커톤 참가자 모집"]
    assert "real:src_t" in card.reason
    assert card.sourceUrl == "https://real.test/1"
    assert f"게시 {_d(0)}" in card.reason and "수집 " in card.reason and "갱신 " in card.reason
    assert card.briefingId >= 7_000_000
    assert card.deadline == _d(5) and card.dday == 5 and card.deadlineCertain is True


def test_real_row_without_body_has_empty_summary_and_no_deadline(tmp_path, monkeypatch, notices_db):
    _profile(monkeypatch, tmp_path, "user-sw", ["software"])
    card = _by_title(_service(tmp_path).today("user-sw").briefings)["소프트웨어학과 졸업요건 안내"]
    assert card.summary == "" and card.deadline is None and card.dday is None and card.deadlineCertain is False


def test_uncertain_deadline_not_marked_certain_and_has_no_dday(tmp_path, notices_db):
    card, pinned = _pinned_card(_service(tmp_path), "불확실한 마감 공지")
    assert card.title == "불확실한 마감 공지"
    assert card.deadline == _d(9) and card.deadlineCertain is False and card.dday is None
    assert "마감 D-" not in card.reason
    assert pinned.alertOffsets == []  # no D-3/D-1 alert on a date the notice does not confirm


def test_issue_1_title_deadline_overrides_wrong_stored_date(tmp_path, notices_db):
    """Issue #1: the card showed the crawler's stored date (D-355) instead of the date in the title."""
    db = store.open_db(notices_db)
    title = f"세아해암학술장학재단 장학생 선발 (~{_dotted(4)} 09:00까지)"
    _add(db, 40, title, deadline=_d(355), certain=0, body="2027-11-24 기준 서류 안내", posted=-1)
    db.close()
    card = _by_title(_service(tmp_path).today("demo-user").briefings)[title]
    assert (card.deadline, card.dday, card.deadlineCertain) == (_d(4), 4, True)
    assert "마감 D-4" in card.reason


def test_issue_1_start_date_is_not_a_deadline(tmp_path, notices_db):
    db = store.open_db(notices_db)
    day = TODAY + timedelta(days=3)
    title = f"[{day.month}월 {day.day}일({'월화수목금토일'[day.weekday()]}) 오전 10시부터 신청 가능] 계절학기 안내"
    _add(db, 41, title, deadline=_d(3), certain=0, body="자세한 내용은 학사 공지를 확인하세요.")
    db.close()
    card, _ = _pinned_card(_service(tmp_path), title)
    assert card.title == title and card.deadline is None and card.dday is None


def test_pin_and_view_use_the_same_deadline_as_the_card(tmp_path, notices_db):
    db = store.open_db(notices_db)
    title = f"장학생 선발 (~{_dotted(-1)} 09:00까지)"
    _add(db, 42, title, deadline=_d(20), certain=0, posted=-5)
    db.close()
    service = _service(tmp_path)
    assert title not in _by_title(service.today("demo-user").briefings)  # expired by its title date
    notice = next(
        n for n in __import__("app.features.notices", fromlist=["x"]).NoticeStore().recent() if n.title == title
    )
    with pytest.raises(Exception) as exc:
        service.pin("demo-user", notice.briefing_id, True)
    assert getattr(exc.value, "code", None) == "DEADLINE_PASSED"


def test_expired_real_notice_excluded(tmp_path, notices_db):
    assert "지난 행사 안내" not in _by_title(_service(tmp_path).today("demo-user").briefings)


def test_duplicate_url_prefers_real_over_synthetic(tmp_path, notices_db):
    cards = _service(tmp_path).today("demo-user").briefings
    same = [c for c in cards if c.sourceUrl == "https://demo.skku.edu/notice/5501"]
    assert len(same) == 1 and same[0].briefingId >= 7_000_000 and "real:" in same[0].reason
    assert not any(c.briefingId == 5501 for c in cards)


def test_synthetic_rows_stay_labelled_when_mixed(tmp_path, notices_db):
    cards = _service(tmp_path).today("demo-user").briefings
    assert any(c.briefingId < 7_000_000 and "synthetic" in c.reason for c in cards)
    assert all(("real:" in c.reason) == (c.briefingId >= 7_000_000) for c in cards)


def test_different_interests_give_different_top_real_pick(tmp_path, monkeypatch, notices_db):
    _profile(monkeypatch, tmp_path, "user-a", ["ai_data"])
    _profile(monkeypatch, tmp_path, "user-b", ["scholarship"])
    service = _service(tmp_path)

    def top_real(user):
        return next(c for c in service.today(user).briefings if c.briefingId >= 7_000_000 and c.deadline == _d(5))

    assert top_real("user-a").title == "인공지능 데이터 해커톤 참가자 모집"
    a = [c.title for c in service.today("user-a").briefings if c.briefingId >= 7_000_000]
    b = [c.title for c in service.today("user-b").briefings if c.briefingId >= 7_000_000]
    assert a.index("인공지능 데이터 해커톤 참가자 모집") < a.index("2027학년도 교내 장학금 신청 안내")
    assert b.index("2027학년도 교내 장학금 신청 안내") < b.index("인공지능 데이터 해커톤 참가자 모집")


def test_real_notice_can_be_viewed_and_pinned(tmp_path, notices_db):
    service = _service(tmp_path)
    card = _by_title(service.today("demo-user").briefings)["인공지능 데이터 해커톤 참가자 모집"]
    service.view("demo-user", card.briefingId)
    assert service.pin("demo-user", card.briefingId, True).isPinned
    assert service.today("demo-user").briefings[0].briefingId == card.briefingId
    assert not service.today("other-user").briefings[0].isPinned


def test_expired_real_notice_cannot_be_pinned(tmp_path, notices_db):
    service = _service(tmp_path)
    expired = next(
        n for n in __import__("app.features.notices", fromlist=["x"]).NoticeStore().recent() if "지난" in n.title
    )
    with pytest.raises(Exception) as exc:
        service.pin("demo-user", expired.briefing_id, True)
    assert getattr(exc.value, "code", None) == "DEADLINE_PASSED"


def test_same_notice_from_two_sources_listed_once_and_freshness_not_called_views(tmp_path, notices_db):
    db = store.open_db(notices_db)
    _add(db, 90, "인공지능 데이터 해커톤 참가자 모집", deadline=_d(5), certain=1, url="https://mirror.test/90")
    db.close()
    cards = _service(tmp_path).today("demo-user").briefings
    assert sum(c.title == "인공지능 데이터 해커톤 참가자 모집" for c in cards) == 1
    assert not any("많이 확인함" in c.reason for c in cards if c.briefingId >= 7_000_000)


def test_same_notice_from_two_boards_has_one_pick(tmp_path, notices_db):
    db = store.open_db(notices_db)
    _add(db, 91, "인공지능 데이터 해커톤 참가자 모집", deadline=_d(5), certain=1, url="https://mirror.test/91")
    db.close()
    cards = _service(tmp_path).today("demo-user").briefings
    assert sum(c.title == "인공지능 데이터 해커톤 참가자 모집" for c in cards) == 1


def test_unconfirmed_past_date_neither_hides_nor_blocks_a_notice(tmp_path, notices_db):
    """A bare title date is a hint only: once it passes, the notice stays listable and pinnable."""
    db = store.open_db(notices_db)
    day = TODAY - timedelta(days=2)
    title = f"{day.month}/{day.day} 진로 특강 안내"
    _add(db, 43, title, posted=-5, body="자세한 내용은 원문을 확인하세요.")
    db.close()
    card, pinned = _pinned_card(_service(tmp_path), title)
    assert card.title == title and card.deadlineCertain is False and card.dday is None
    assert pinned.isPinned and pinned.alertOffsets == []


def test_deadline_is_extracted_once_per_notice_content(tmp_path, notices_db, monkeypatch):
    from app.features.briefing import real_notices

    calls = []
    original = real_notices._extract
    monkeypatch.setattr(real_notices, "_DEADLINES", {})
    monkeypatch.setattr(real_notices, "_extract", lambda n, body, today: calls.append(n.id) or original(n, body, today))
    service = _service(tmp_path)
    service.today("demo-user")
    first = len(calls)
    service.today("demo-user")
    assert first > 0 and len(calls) == first  # second read: every result from the cache

    db = store.open_db(notices_db)  # an edited notice (new content hash) is read again
    _add(
        db, 1, "인공지능 데이터 해커톤 참가자 모집", body=f"AI 경진대회. 신청 마감: {_md(7)}", url="https://real.test/1"
    )
    db.close()
    card = _by_title(service.today("demo-user").briefings)["인공지능 데이터 해커톤 참가자 모집"]
    assert len(calls) == first + 1 and card.deadline == _d(7)


def test_a_multi_stage_notice_shows_the_next_stage_as_days_pass(tmp_path, notices_db):
    """Card deadline = the next stated closing date for that day (cached per day, not once per process)."""
    from app.features.briefing import real_notices

    db = store.open_db(notices_db)
    body = f"1차 서류 접수: ~{_md(3)}\n2차 합격자 온라인 신청: ~{_md(20)}"
    _add(db, 9, "정부초청 장학생 선발 안내", body=body)
    db.close()

    def deadline(day):
        rows = real_notices.real_rows({"interests": []}, day)
        row = next(r for r in rows if r["title"] == "정부초청 장학생 선발 안내")
        return row["deadline"], row["deadline_certain"]

    assert deadline(TODAY) == (_d(3), 1)
    assert deadline(TODAY + timedelta(days=5)) == (_d(20), 1)
    assert deadline(TODAY) == (_d(3), 1)


def test_mirrored_copies_prefer_a_confirmed_deadline(tmp_path, notices_db):
    """The newest copy may carry only a hint; an older copy's confirmed deadline still governs the group."""
    db = store.open_db(notices_db)
    title = "해외 봉사단 참가자 모집 안내"
    _add(db, 92, title, posted=0, body=f"봉사 활동 기간 ~{_md(9)}", url="https://mirror.test/92")
    _add(db, 93, title, posted=-1, body=f"신청 마감: {_md(5)}", url="https://mirror.test/93")
    db.close()
    card, _ = _pinned_card(_service(tmp_path), title)
    assert (card.deadline, card.deadlineCertain, card.dday) == (_d(5), True, 5)


def test_a_title_marked_closed_is_not_listed(tmp_path, notices_db):
    """ "(완료)", "(마감)" in the title: the office closed the notice, whatever dates its body still lists."""
    db = store.open_db(notices_db)
    _add(db, 94, "계절수업 학점교류 수강 안내(완료)", body=f"- 서울과학기술대학교: {_md(3)}까지")
    _add(db, 95, "멘토링 참가자 모집 (마감임박)", body=f"신청 마감: {_md(1)}")
    db.close()
    titles = [row["title"] for row in BriefingRepository(tmp_path / "briefing.db").notices("demo-user")]
    assert "계절수업 학점교류 수강 안내(완료)" not in titles
    assert "멘토링 참가자 모집 (마감임박)" in titles
