"""Read-only notice adapter over a synthetic notices.db."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from tools.crawl import store  # noqa: E402

from app.features.notices import NoticeStore  # noqa: E402


@pytest.fixture
def db_path(tmp_path):
    db = store.open_db(tmp_path / "notices.db")
    base = dict(source_id="src_t", deadline_certain=0)
    store.upsert(
        db,
        {
            **base,
            "url": "https://a.test/1",
            "title": "수강신청 안내",
            "posted_at": "2026-12-01",
            "body": "문의 help@school.test 로 연락. 12/20 까지",
            "deadline": "2026-12-20",
            "deadline_certain": 1,
        },
        "n",
    )
    store.upsert(
        db,
        {
            **base,
            "url": "https://a.test/2",
            "title": "장학 안내",
            "posted_at": "2026-11-20",
            "body": None,
            "deadline": None,
        },
        "n",
    )
    db.close()
    return tmp_path / "notices.db"


def test_missing_db_yields_nothing(tmp_path):
    s = NoticeStore(tmp_path / "none.db")
    assert not s.available() and s.recent() == [] and s.search("수강") == [] and s.briefing_rows() == []


def test_recent_label_citation_and_email_masking(db_path):
    s = NoticeStore(db_path)
    first = s.recent()[0]
    assert first.label == "real:src_t" and first.citation()["source_url"] == "https://a.test/1"
    assert first.citation()["date"] == "2026-12-01"
    assert "help@school.test" not in (first.excerpt or "") and "[email]" in first.excerpt


def test_missing_info_is_not_invented(db_path):
    row = {r["title"]: r for r in NoticeStore(db_path).briefing_rows()}["장학 안내"]
    assert row["summary"] == "" and row["deadline"] is None and row["deadline_certain"] == 0
    assert row["briefing_id"] >= 7_000_000


def test_search_requires_terms_and_cites(db_path):
    s = NoticeStore(db_path)
    assert [n.title for n in s.search("수강신청")] == ["수강신청 안내"]
    assert s.search("") == [] and s.search("없는내용") == []


def test_store_is_read_only(db_path):
    import sqlite3

    ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("DELETE FROM notices")


def test_duplicate_content_is_deduped_and_alternative_urls_preserved(db_path):
    db = store.open_db(db_path)
    store.upsert(
        db,
        {
            "source_id": "src_mirror",
            "url": "https://mirror.test/1",
            "title": "수강신청 안내",
            "posted_at": "2026-12-01",
            "body": "문의 help@school.test 로 연락. 12/20 까지",
            "deadline": "2026-12-20",
            "deadline_certain": 1,
        },
        "n",
    )
    db.close()

    notices = NoticeStore(db_path).recent()
    assert [notice.url for notice in notices].count("https://a.test/1") == 1
    primary = next(notice for notice in notices if notice.title == "수강신청 안내")
    assert primary.url == "https://a.test/1"
    assert primary.alternative_urls == ("https://mirror.test/1",)
    assert primary.citation()["alternative_urls"] == ["https://mirror.test/1"]
    assert len(NoticeStore(db_path).search("수강신청")) == 1
    assert len(NoticeStore(db_path).briefing_rows()) == 2


def test_deadline_is_reread_from_text_like_home(tmp_path, monkeypatch):
    """Issue #1: a deadline stored by an older extractor (here the job's start date) must not reach chat or pins.
    The store re-reads the text with the same rule as home (`real_notices.notice_deadline`)."""
    from datetime import date

    from app.features.briefing import real_notices

    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-08")
    db = store.open_db(tmp_path / "notices.db")
    body = "근무기간: 2027.1.1.~2027.2.28.\n제출기한: ~ 2026년 12월 16일(수) 23:00까지"
    rec = {
        "source_id": "src_t",
        "url": "https://a.test/9",
        "title": "행정조교 모집",
        "posted_at": "2026-12-02",
        "body": body,
        "deadline": "2027-01-01",
        "deadline_certain": 1,
    }
    store.upsert(db, rec, "n")
    db.close()
    notice = NoticeStore(tmp_path / "notices.db").recent()[0]
    home = real_notices.notice_deadline(notice, body, None, date(2026, 12, 8))
    assert (notice.deadline, notice.deadline_certain) == ("2026-12-16", True) == home
