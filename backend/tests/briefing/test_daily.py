"""Daily Today's Pick (FR-F3-01, NFR-PER-11, UC-06 E1): one list per user per day, made by the early-morning job.

With CP_BRIEFING_DAILY=1 the API serves the saved list: new notices appear only with the next daily run, user
actions (pin) apply at once, and a missing run shows the previous list marked stale. Without it nothing changes.
"""

import json
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401
from tools.crawl import store  # noqa: E402

from app.fakes.state import KST  # noqa: E402
from app.features.briefing import daily, schedule  # noqa: E402
from app.features.briefing.repo import BriefingRepository  # noqa: E402
from app.features.briefing.service import Service  # noqa: E402
from app.features.memory import db as memory_db  # noqa: E402

DAY = date(2026, 12, 8)


def _md(day: date) -> str:
    return f"{day.month}/{day.day}"


def _add(db, n, title, *, deadline_in=None, posted=DAY):
    body = f"신청 마감: {_md(DAY + timedelta(days=deadline_in))}" if deadline_in is not None else "안내"
    store.upsert(
        db,
        {
            "source_id": "src_t",
            "url": f"https://real.test/{n}",
            "title": title,
            "posted_at": posted.isoformat(),
            "body": body,
            "deadline": None,
            "deadline_certain": 0,
        },
        "n",
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", DAY.isoformat())
    monkeypatch.setenv("CP_BRIEFING_DAILY", "1")
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    monkeypatch.setenv("CP_DB", str(tmp_path / "app.db"))  # briefing and profile share one file, as in the demo
    memory_db.reset()
    c = memory_db.conn()
    for user, interests in (("ana", ["scholarship"]), ("ben", ["ai_data"])):
        c.execute(
            "INSERT OR REPLACE INTO users(user_id,onboarding_done,department,interests) VALUES(?,1,?,?)",
            (user, "소프트웨어학과", json.dumps(interests)),
        )
    c.commit()
    db = store.open_db(tmp_path / "notices.db")
    _add(db, 1, "교내 장학금 신청 안내", deadline_in=5)
    _add(db, 2, "AI 해커톤 참가자 모집", deadline_in=6)
    db.close()
    yield tmp_path
    memory_db.reset()


def _service(_path=None) -> Service:
    return Service(BriefingRepository())


def _saved_users(path) -> set[str]:
    with sqlite3.connect(path / "app.db") as conn:
        return {r[0] for r in conn.execute("SELECT DISTINCT user_id FROM daily_briefings")}


def _titles(today) -> list[str]:
    return [c.title for c in today.briefings]


def _new_notice(path, title, deadline_in=2):
    db = store.open_db(path / "notices.db")
    _add(db, 99, title, deadline_in=deadline_in)
    db.close()


def _set_day(monkeypatch, day: date):
    monkeypatch.setenv("CP_FAKE_TODAY", day.isoformat())


# --- read path ----------------------------------------------------------------------------------------------------


def test_without_daily_mode_nothing_is_saved_and_new_notices_show_at_once(env, monkeypatch):
    monkeypatch.delenv("CP_BRIEFING_DAILY")
    service = _service(env)
    first = service.today("ana")
    assert (first.briefDate, first.isStale) == (DAY.isoformat(), False)
    _new_notice(env, "긴급 장학 서류 제출")
    assert "긴급 장학 서류 제출" in _titles(service.today("ana"))
    assert _saved_users(env) == set()


def test_first_visit_makes_todays_list_and_new_notices_wait_for_the_daily_run(env):
    service = _service(env)
    first = service.today("ana")
    assert (first.briefDate, first.isStale) == (DAY.isoformat(), False)
    _new_notice(env, "긴급 장학 서류 제출")
    assert _titles(service.today("ana")) == _titles(first)  # updates only with the daily run
    report = daily.run_once(skip_collect=True)
    assert report["users"] == 1
    assert "긴급 장학 서류 제출" in _titles(service.today("ana"))


def test_pin_applies_at_once_and_a_viewed_card_keeps_its_place_until_the_next_run(env):
    service = _service(env)
    cards = service.today("ana").briefings
    low, viewed = cards[-2], cards[0]
    service.pin("ana", low.briefingId, True)
    service.view("ana", viewed.briefingId)
    after = service.today("ana").briefings
    assert after[0].briefingId == low.briefingId and after[0].isPinned
    assert [c.briefingId for c in after[1:]] == [c.briefingId for c in cards if c.briefingId != low.briefingId]
    service.pin("ana", low.briefingId, False)
    assert [c.briefingId for c in service.today("ana").briefings] == [c.briefingId for c in cards]


def test_missing_daily_run_shows_the_previous_list_marked_stale(env, monkeypatch):
    service = _service(env)
    yesterday = service.today("ana")
    _set_day(monkeypatch, DAY + timedelta(days=1))
    today = service.today("ana")
    assert (today.briefDate, today.isStale) == (DAY.isoformat(), True)
    assert _titles(today) == _titles(yesterday)
    scholarship = next(c for c in today.briefings if c.title == "교내 장학금 신청 안내")
    assert scholarship.dday == 4  # D-day is always counted from the real today
    daily.run_once(skip_collect=True)
    fresh = service.today("ana")
    assert (fresh.briefDate, fresh.isStale) == ((DAY + timedelta(days=1)).isoformat(), False)


def test_a_closed_deadline_leaves_the_saved_list_on_read(env, monkeypatch):
    service = _service(env)
    _set_day(monkeypatch, DAY + timedelta(days=5))  # deadline day: still open
    assert "교내 장학금 신청 안내" in _titles(service.today("ana"))
    _set_day(monkeypatch, DAY + timedelta(days=6))
    stale = service.today("ana")
    assert stale.isStale and "교내 장학금 신청 안내" not in _titles(stale)


def test_a_list_older_than_yesterday_is_replaced_not_shown_stale(env, monkeypatch):
    service = _service(env)
    service.today("ana")
    _new_notice(env, "긴급 장학 서류 제출", deadline_in=4)
    _set_day(monkeypatch, DAY + timedelta(days=2))
    today = service.today("ana")
    assert (today.briefDate, today.isStale) == ((DAY + timedelta(days=2)).isoformat(), False)
    assert "긴급 장학 서류 제출" in _titles(today)


def test_profile_change_remakes_todays_list(env):
    service = _service(env)
    service.today("ana")
    c = memory_db.conn()
    c.execute("UPDATE users SET interests=? WHERE user_id=?", (json.dumps(["ai_data"]), "ana"))
    c.commit()
    _new_notice(env, "긴급 장학 서류 제출")
    remade = service.today("ana")
    assert remade.isStale is False and "긴급 장학 서류 제출" in _titles(remade)


def test_users_do_not_share_lists(env):
    service = _service(env)
    a, b = service.today("ana"), service.today("ben")
    service.pin("ana", a.briefings[-1].briefingId, True)
    assert service.today("ben") == b
    assert _saved_users(env) == {"ana", "ben"}


@pytest.mark.parametrize(("clock_time", "day"), [("05:59", DAY - timedelta(days=1)), ("06:00", DAY)])
def test_the_new_list_is_shown_from_publish_time(monkeypatch, clock_time, day):
    monkeypatch.delenv("CP_FAKE_TODAY", raising=False)
    hour, minute = map(int, clock_time.split(":"))
    assert schedule.brief_date(datetime(2026, 12, 8, hour, minute, tzinfo=KST)) == day


def test_before_publish_time_yesterdays_list_is_current_not_stale(env, monkeypatch):
    service = _service(env)
    service.today("ana")  # list for DAY
    monkeypatch.setattr(schedule, "brief_date", lambda: DAY)  # 03:00 on DAY+1: DAY's list is still the current one
    _set_day(monkeypatch, DAY + timedelta(days=1))
    daily.run_once(skip_collect=True)  # 05:00 run makes DAY+1's list, not shown before 06:00
    shown = service.today("ana")
    assert (shown.briefDate, shown.isStale) == (DAY.isoformat(), False)


# --- the job ------------------------------------------------------------------------------------------------------


def test_daily_run_covers_active_users_only(env):
    service = _service(env)
    service.today("ana")  # visited: active
    report = daily.run_once(skip_collect=True)
    assert report["users"] == 1  # ben never opened Today's Pick: made on his first visit
    assert _saved_users(env) == {"ana"}


def test_daily_run_skips_users_who_left_onboarding(env):
    service = _service(env)
    service.today("ana")
    c = memory_db.conn()
    c.execute("UPDATE users SET onboarding_done=0 WHERE user_id='ana'")
    c.commit()
    assert daily.run_once(skip_collect=True)["users"] == 0


def test_collect_runs_the_crawler_on_enabled_allowed_notice_boards(env, monkeypatch):
    calls = []

    def runner(cmd, **kwargs):
        calls.append((cmd, kwargs))
        out = {
            "results": [{"inserted": 2, "updated": 1, "unchanged": 4, "skipped": None}],
            "requests": 9,
            "stopped": None,
        }
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(out) + "\n", stderr="")

    report = daily.collect(runner=runner)
    ((cmd, kwargs),) = calls
    ids = [cmd[i + 1] for i, part in enumerate(cmd) if part == "--source-id"]
    registry = {s["source_id"]: s for s in json.loads(daily.registry_path().read_text(encoding="utf-8"))["sources"]}
    assert ids and all(registry[i]["enabled"] for i in ids)
    assert all(registry[i]["robots_status"] == "allowed" and registry[i]["source_type"] == "notice_board" for i in ids)
    assert cmd[cmd.index("--db") + 1] == str(env / "notices.db")
    assert kwargs["timeout"] > 0 and Path(kwargs["cwd"]).joinpath("tools", "crawl", "run.py").is_file()
    assert (report["inserted"], report["updated"], report["requests"], report["error"]) == (2, 1, 9, None)


def _fails_with(outcome):
    def runner(cmd, **kwargs):
        if isinstance(outcome, BaseException):
            raise outcome
        return subprocess.CompletedProcess(cmd, *outcome)

    return runner


@pytest.mark.parametrize(
    ("outcome", "error"),
    [
        (subprocess.TimeoutExpired("crawl", 1800), "timeout after 1800s"),
        (FileNotFoundError("python"), "crawler not started: python"),
        ((1, "", "Traceback\nKeyError: 'src_x'\n"), "crawler exit 1: KeyError: 'src_x'"),
        ((0, "partial output", ""), "unreadable crawler output"),
    ],
)
def test_a_failing_crawler_still_lets_the_daily_list_be_made(env, outcome, error):
    _service(env).today("ana")
    report = daily.run_once(runner=_fails_with(outcome))
    assert (report["collect"]["error"], report["users"]) == (error, 1)


def test_collect_hands_the_crawler_an_absolute_database_path(env, monkeypatch):
    """The crawler runs from the repo root, the API from backend/: a relative CP_NOTICES_DB must name one file."""
    monkeypatch.chdir(env)
    monkeypatch.setenv("CP_NOTICES_DB", "notices.db")
    seen = []
    daily.collect(runner=lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, "{}", ""))
    assert seen[0][seen[0].index("--db") + 1] == str((env / "notices.db").resolve())


def test_one_failing_user_does_not_stop_the_others(env, monkeypatch):
    service = _service(env)
    service.today("ana")
    service.today("ben")
    real = BriefingRepository.onboarding_done

    def flaky(self, user_id):
        if user_id == "ana":
            raise sqlite3.OperationalError("database is locked")
        return real(self, user_id)

    monkeypatch.setattr(BriefingRepository, "onboarding_done", flaky)
    report = daily.run_once(skip_collect=True)
    assert (report["users"], report["failed"]) == (1, 1)


def test_serve_survives_a_failed_run(monkeypatch):
    clock_now = [datetime(2026, 12, 8, 4, 59, tzinfo=KST)]
    runs = []

    def sleep(seconds):
        clock_now[0] += timedelta(seconds=seconds)

    def run_once(**kwargs):
        runs.append(kwargs)
        if len(runs) == 1:
            raise sqlite3.OperationalError("database is locked")
        raise KeyboardInterrupt

    monkeypatch.setattr(daily, "run_once", run_once)
    with pytest.raises(KeyboardInterrupt):
        daily.serve(now=lambda: clock_now[0], sleep=sleep)
    assert len(runs) == 2 and clock_now[0] == datetime(2026, 12, 9, 5, 0, tzinfo=KST)


def test_serve_refuses_skip_collect():
    with pytest.raises(SystemExit):
        daily.main(["--serve", "--skip-collect"])


def test_only_one_daily_run_at_a_time(env):
    with daily.run_lock(BriefingRepository().path) as held:
        assert held
        assert daily.run_once(skip_collect=True) == {"skipped": "another daily run is in progress"}


@pytest.mark.parametrize(
    ("now", "hours", "expected", "batch"),
    [
        (datetime(2026, 12, 8, 4, 59, tzinfo=KST), 24, datetime(2026, 12, 8, 5, 0, tzinfo=KST), True),
        (datetime(2026, 12, 8, 5, 0, tzinfo=KST), 24, datetime(2026, 12, 9, 5, 0, tzinfo=KST), True),
        (datetime(2026, 12, 8, 13, 0, tzinfo=KST), 6, datetime(2026, 12, 8, 17, 0, tzinfo=KST), False),
        (datetime(2026, 12, 8, 23, 30, tzinfo=KST), 6, datetime(2026, 12, 9, 5, 0, tzinfo=KST), True),
    ],
)
def test_next_slot(now, hours, expected, batch):
    assert schedule.next_slot(now, run_at="05:00", every_hours=hours) == (expected, batch)


def test_serve_waits_for_the_slot_then_runs(monkeypatch):
    clock_now = [datetime(2026, 12, 8, 4, 58, tzinfo=KST)]
    naps, runs = [], []

    def now():
        return clock_now[0]

    def sleep(seconds):
        naps.append(seconds)
        clock_now[0] += timedelta(seconds=seconds)

    def run_once(**kwargs):
        runs.append(kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(daily, "run_once", run_once)
    with pytest.raises(KeyboardInterrupt):
        daily.serve(now=now, sleep=sleep)
    assert naps == [60.0, 60.0] and runs == [{"lists": True}]


def test_enabled_sources_are_allowed_notice_boards():
    sources = json.loads(daily.registry_path().read_text(encoding="utf-8"))["sources"]
    enabled = [s for s in sources if s["enabled"]]
    assert enabled
    assert all(s["robots_status"] == "allowed" and s["source_type"] == "notice_board" for s in enabled)
    assert set(daily.collect_sources()) == {s["source_id"] for s in enabled}
