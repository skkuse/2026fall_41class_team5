import json
from datetime import datetime

from app.campus_life import notices
from app.campus_life.provider import KST
from app.campus_life.service import CampusLifeService
from app.features.notices.repo import RealNotice

NOW = datetime(2026, 12, 4, 9, tzinfo=KST)


def notice(ident, title, url=None, posted="2026-12-02"):
    url = url or f"https://www.skku.edu/n?{ident}"
    return RealNotice(ident, "src", title, url, posted, "2027-11-24", True, "")


class Store:
    def __init__(self, items):
        self.items = items

    def recent(self, _limit):
        return self.items


def test_title_deadline_is_explicit_and_weekday_checked():
    closes = notices.title_deadline("장학생 선발(~12.07(월) 09:00까지)", "2026-12-01")
    assert closes == datetime(2026, 12, 7, 9, tzinfo=KST)
    assert notices.title_deadline("입주기업 모집(~12/17)", "2026-12-02").day == 17
    assert notices.title_deadline("장학생 선발(~12.07(화)까지)", "2026-12-01") is None  # wrong weekday
    assert notices.title_deadline("셔틀버스 시범운행 (10/19~12/18)", "2026-11-09") is None  # period
    assert notices.title_deadline("운동장 신청 [12월 10일부터 신청 가능]", "2026-12-02") is None


def test_only_verified_future_official_notices_are_returned(tmp_path, monkeypatch):
    items = [
        notice(1, "재단 장학생 선발(~12.14(월) 09:00까지)"),
        notice(2, "지난 장학생 선발(~12.01까지)", posted="2026-11-01"),
        notice(3, "행정직원 모집(~12/08까지)"),
        notice(4, "확인 안 한 장학(~12.20까지)"),
        notice(5, "외부 장학(~12.20까지)", url="https://example.com/x"),
        notice(6, "학생 참여 모집(~12.30까지)"),
    ]
    found = notices.candidates(NOW, Store(items))
    assert [item["id"] for item in found] == [1, 4, 6]
    record = tmp_path / "verified.json"
    record.write_text(
        json.dumps(
            {
                "notices": {
                    item["url"]: {"ok": True, "deadline": item["deadline"], "checkedAt": "2026-12-04"}
                    for item in found
                    if item["id"] != 4
                }
            }
        )
    )
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(record))
    result = notices.verified([], NOW, Store(items))
    assert [item["id"] for item in result["school"]] == [1]
    assert [item["id"] for item in result["opportunities"]] == [6]
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(tmp_path / "missing.json"))
    assert notices.verified([], NOW, Store(items)) == {"school": [], "opportunities": []}


def test_draft_add_and_remove_changes_todays_classes(tmp_path, monkeypatch):
    from app.features.memory import db
    from app.features.timetable.beta import BetaTimetableService

    monkeypatch.setenv("CP_DB", str(tmp_path / "draft.db"))
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "none.db"))
    db.reset()
    timetable = BetaTimetableService()
    today = "월화수목금토일"[datetime.now(KST).weekday()]
    course = next(c for c in timetable.search("", 1, 50)["items"])
    block = {"day": today, "start": "09:00", "end": "10:15"}
    timetable._items[course["id"]] = {**course, "times": [block]}
    monkeypatch.setattr("app.campus_life.service.BetaTimetableService", lambda: timetable)
    service = CampusLifeService()

    def classes(user):
        return [e for e in service.today(user) if e["eventType"] == "timetable" and e["provenance"] == "user_selected"]

    assert classes("a") == []
    timetable.add("a", course["id"])
    assert [e["title"] for e in classes("a")] == [course["name"]]
    assert classes("b") == []
    timetable.remove("a", course["id"])
    assert classes("a") == []
    db.reset()


def test_body_deadline_counts_only_when_the_page_check_confirmed_it(tmp_path, monkeypatch):
    dated = RealNotice(
        7,
        "src",
        "2027학년도 1학기 대계열 학과진입 안내",
        "https://www.skku.edu/n?7",
        "2026-12-02",
        "2026-12-18",
        True,
        "",
    )
    other = RealNotice(8, "src", "장학생 모집 안내", "https://www.skku.edu/n?8", "2026-12-02", "2026-12-20", True, "")
    record = tmp_path / "verified.json"
    record.write_text(
        json.dumps(
            {
                "notices": {
                    dated.url: {"ok": True, "deadline": "2026-12-18", "method": "title+body-date", "checkedAt": "x"},
                    other.url: {"ok": True, "deadline": "2026-12-19", "method": "title+body-date", "checkedAt": "x"},
                }
            }
        )
    )
    monkeypatch.setenv("CP_NOTICE_VERIFIED", str(record))
    assert notices.candidates(NOW, Store([dated, other])) == []  # no check passed in: title dates only
    result = notices.verified([], NOW, Store([dated, other]))
    assert [(i["id"], i["deadline"][:10]) for i in result["school"]] == [(7, "2026-12-18")]  # 8: date differs
