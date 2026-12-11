"""Crawler tests: recorded tiny synthetic HTML, a fake opener, no network."""

import sqlite3
import sys
import urllib.error
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.crawl import fetch, parse, robots, run, store  # noqa: E402

LIST = """<ul class="board-list-wrap">
<li><dl class="board-list-content-wrap"><dt class="board-list-content-title">
<a href="?mode=view&amp;articleNo=101&amp;article.offset=0&amp;articleLimit=10" title="자세히 보기">
  수강신청 안내 (~12/20)
</a></dt><dd class="board-list-content-info"><ul><li>공지</li><li>담당자</li><li>2026-12-01</li><li>조회수<span>9</span></li></ul></dd></dl></li>
<li><dl class="board-list-content-wrap"><dt class="board-list-content-title">
<a href="?mode=view&amp;articleNo=102&amp;article.offset=0&amp;articleLimit=10">장학 신청</a>
</dt><dd class="board-list-content-info"><ul><li>102</li><li>담당자</li><li>2026-11-30</li></ul></dd></dl></li>
<li><dl class="board-list-content-wrap"><dt class="board-list-content-title">
<a href="?mode=view&amp;articleNo=103">날짜 없음</a>
</dt><dd class="board-list-content-info"><ul><li>103</li></ul></dd></dl></li>
</ul>"""
DETAIL = (
    '<dl class="board-write-box"><dt>게시글 내용</dt><dd><pre class="pre">신청 기간 12/3 ~ 12/20 까지.\n'
    "문의 02-000-0000</pre></dd></dl>"
)
BASE = "https://www.example.test/board.do"


def test_parse_list_extracts_title_url_date_and_skips_rows_without_date():
    items, failures = parse.parse_list(LIST, BASE)
    assert [i.article_no for i in items] == ["101", "102"]
    assert items[0].title == "수강신청 안내 (~12/20)"
    assert items[0].url == f"{BASE}?mode=view&articleNo=101"
    assert items[0].posted_at == date(2026, 12, 1)
    assert failures == 1  # row 103 has no posted date: counted, never invented
    assert not hasattr(items[0], "author")


def test_parse_detail_text():
    assert "12/3 ~ 12/20" in parse.parse_detail(DETAIL)
    assert parse.parse_detail("<html>nothing</html>") is None


def test_robots_rules_and_unknown():
    body = "User-agent: *\nDisallow: /private/\n"
    assert robots.is_allowed(body, "CampusPilotStudentProject/0.1", "/board.do") is True
    assert robots.is_allowed(body, "CampusPilotStudentProject/0.1", "/private/x") is False
    assert robots.verdict(200, "User-agent: *\n\nSitemap: x\n") == "allowed"
    assert robots.verdict(200, "User-agent: *\nDisallow: /\n") == "disallowed"
    assert robots.verdict(None, "") == "unknown"
    assert robots.verdict(404, "") == "allowed"  # RFC 9309: no robots file = no restrictions
    assert robots.verdict(503, "") == "unknown"


class FakeResp:
    def __init__(self, status=200, body=b"", headers=None):
        self.status, self._body, self.headers = status, body, headers or {}

    def read(self):
        return self._body

    def close(self):
        pass


class FakeOpener:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, req, timeout=None):
        self.calls.append((req.full_url, dict(req.header_items())))
        r = self.routes[req.full_url]
        if isinstance(r, Exception):
            raise r
        return r


def _fetcher(opener, sleeps, budget=50):
    return fetch.PoliteFetcher(opener=opener, sleep=sleeps.append, clock=lambda: 0.0, budget=budget)


def test_fetcher_ua_delay_and_budget():
    sleeps = []
    op = FakeOpener({"https://a.test/1": FakeResp(body=b"x"), "https://a.test/2": FakeResp(body=b"y")})
    f = _fetcher(op, sleeps, budget=2)
    f.get("https://a.test/1")
    f.get("https://a.test/2")
    assert op.calls[0][1]["User-agent"] == "CampusPilotStudentProject/0.1"
    assert sleeps and min(sleeps) >= 2.0
    assert f.requests == 2
    try:
        f.get("https://a.test/3")
    except fetch.BudgetExceeded:
        pass
    else:
        raise AssertionError("budget not enforced")


def test_fetcher_conditional_304_and_retry_after():
    sleeps = []
    e304 = urllib.error.HTTPError("https://a.test/1", 304, "NM", {}, None)
    e429 = urllib.error.HTTPError("https://a.test/2", 429, "TM", {"Retry-After": "7"}, None)
    op = FakeOpener({"https://a.test/1": e304, "https://a.test/2": e429})
    f = _fetcher(op, sleeps)
    r = f.get("https://a.test/1", etag='"abc"')
    assert r.status == 304 and op.calls[0][1]["If-none-match"] == '"abc"'
    r = f.get("https://a.test/2")
    assert r.status == 429 and r.retry_after == 7
    assert f.stopped  # a 429 ends this run: no retry storm
    try:
        f.get("https://a.test/1")
    except fetch.Stopped:
        pass
    else:
        raise AssertionError("fetcher kept requesting after 429")


def test_store_upsert_idempotent_and_hash(tmp_path):
    db = store.open_db(tmp_path / "n.db")
    rec = dict(
        source_id="src_x",
        url="https://a.test/n?articleNo=1",
        title="T",
        posted_at="2026-12-01",
        body="본문 12/20 까지",
        deadline="2026-12-20",
        deadline_certain=1,
    )
    assert store.upsert(db, rec, now="2026-12-02T00:00:00") == "inserted"
    assert store.upsert(db, rec, now="2026-12-02T01:00:00") == "unchanged"
    assert store.upsert(db, {**rec, "body": "바뀐 본문"}, now="2026-12-02T02:00:00") == "updated"
    rows = db.execute("SELECT * FROM notices").fetchall()
    assert len(rows) == 1
    r = dict(rows[0])
    assert r["collected_at"] == "2026-12-02T00:00:00" and r["updated_at"] == "2026-12-02T02:00:00"
    assert len(r["content_hash"]) == 64
    assert "author" not in r


def _routes():
    return {
        BASE: FakeResp(body=LIST.encode(), headers={"ETag": '"l1"'}),
        f"{BASE}?mode=view&articleNo=101": FakeResp(body=DETAIL.encode()),
        f"{BASE}?mode=view&articleNo=102": FakeResp(body=b"<html>broken</html>"),
    }


SRC = {"source_id": "src_t", "url": BASE, "robots_status": "allowed", "name": "t"}


def test_run_source_end_to_end_with_failures(tmp_path):
    f = _fetcher(FakeOpener(_routes()), [])
    db = store.open_db(tmp_path / "n.db")
    res = run.crawl_source(SRC, f, db, limit=20, now="2026-12-02T00:00:00")
    assert res["inserted"] == 2 and res["detail_failures"] == 1 and res["list_failures"] == 1
    assert f.requests == 3  # 1 list + 2 details
    rows = {r["url"]: dict(r) for r in db.execute("SELECT * FROM notices")}
    ok = rows[f"{BASE}?mode=view&articleNo=101"]
    assert ok["deadline"] == "2026-12-20" and ok["deadline_certain"] == 1
    bad = rows[f"{BASE}?mode=view&articleNo=102"]
    assert bad["body"] is None and bad["deadline"] is None  # missing text is never invented
    f2 = _fetcher(FakeOpener(_routes()), [])
    res2 = run.crawl_source(SRC, f2, db, limit=20, now="2026-12-03T00:00:00")
    assert res2["inserted"] == 0 and db.execute("SELECT COUNT(*) FROM notices").fetchone()[0] == 2


def test_run_respects_limit_and_refuses_unallowed_robots(tmp_path):
    db = store.open_db(tmp_path / "n.db")
    f = _fetcher(FakeOpener(_routes()), [])
    res = run.crawl_source(SRC, f, db, limit=1, now="2026-12-02T00:00:00")
    assert res["inserted"] == 1 and f.requests == 2
    for status in ("unchecked", "allowed-presumed", "unknown", "disallowed"):
        f3 = _fetcher(FakeOpener(_routes()), [])
        res3 = run.crawl_source({**SRC, "robots_status": status}, f3, db, limit=5, now="x")
        assert res3["skipped"] == f"robots_status={status}" and f3.requests == 0


def test_path_allowed_honours_robots_disallow():
    assert run.path_allowed("User-agent: *\nDisallow: /board.do\n", BASE) is False
    assert run.path_allowed("User-agent: *\nDisallow:\n", BASE) is True


def test_db_has_no_pii_columns(tmp_path):
    db = store.open_db(tmp_path / "n.db")
    cols = {r[1] for r in db.execute("PRAGMA table_info(notices)")}
    assert {"source_id", "url", "posted_at", "collected_at", "updated_at", "content_hash"} <= cols
    assert not cols & {"author", "writer", "email", "name"}
    assert isinstance(db, sqlite3.Connection)


def test_registry_update_records_evidence_and_never_presumes():
    from tools.crawl import registry_update as ru

    reg = {
        "sources": [
            {"source_id": "a", "url": "https://h1.test/x/notice.do", "robots_status": "unchecked"},
            {"source_id": "b", "url": "https://h2.test/notice.do", "robots_status": "unchecked"},
            {"source_id": "c", "url": "https://h1.test/private/n.do", "robots_status": "unchecked"},
        ]
    }
    assert ru.apply_robots(reg, "h1.test", 200, "User-agent: *\nDisallow: /private/\n", "2026-12-02") == 2
    s = {x["source_id"]: x for x in reg["sources"]}
    assert s["a"]["robots_status"] == "allowed" and s["c"]["robots_status"] == "disallowed"
    assert s["a"]["robots_evidence"]["checked_at"] == "2026-12-02"
    ru.apply_robots(reg, "h2.test", None, "", "2026-12-02", note="timeout")
    assert s["b"]["robots_status"] == "unknown" and s["b"]["robots_evidence"]["http_status"] is None
    assert "allowed-presumed" not in ru.VALID
