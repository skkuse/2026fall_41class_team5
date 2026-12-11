"""Verified real notices for the beta home. Rules are code; nothing is invented.

A notice is shown only when all of these hold:
1. it comes from the official site in the local notices DB (read-only);
2. its TITLE states the closing date explicitly (the crawler's stored deadline is not trusted: it has
   been wrong), and a weekday written in the title matches the calendar; or, for a title without a date, the
   deadline re-read from the body by the shared rule (RealNotice.deadline, the same date chat and pins use) was
   found on the source page together with the title (record method "title+body-date");
3. the closing time has not passed;
4. `scripts/verify_notices.py` fetched the source page and found that title and date on it.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, time
from pathlib import Path
from urllib.parse import urlsplit

from app.features.briefing import relevance
from app.features.notices import NoticeStore
from app.features.notices.repo import default_path

from .provider import KST

OFFICIAL_HOSTS = {"www.skku.edu"}
_CATEGORY = (
    ("excluded", ("행정직원", "조교 모집", "교원", "채용", "직원 모집", "입찰")),
    ("scholarship", ("장학",)),
    (
        "academic",
        ("수강", "성적", "졸업", "등록금", "휴학", "복학", "학위", "계절학기", "전과", "복수전공", "학과진입"),
    ),
    ("opportunity", ("모집", "공모", "참여", "서포터즈", "대회", "동아리")),
)
# "~12/17", "~12.14(월) 09:00까지", "(~12/08(화)까지)". Ranges such as "(10/19~12/18)" describe a
# period, not a closing date, unless followed by 까지.
_DEADLINE = re.compile(
    r"~\s*(?:(?P<year>20\d{2})\s*[./]\s*)?(?P<month>\d{1,2})\s*[./]\s*(?P<day>\d{1,2})\.?"
    r"\s*(?:\((?P<weekday>[월화수목금토일])\))?\s*(?:(?P<hour>\d{1,2}):(?P<minute>\d{2}))?\s*(?P<until>까지)?"
)


def category(title: str) -> str | None:
    for name, words in _CATEGORY:
        if any(word in title for word in words):
            return None if name == "excluded" else name
    return None


def title_deadline(title: str, posted_at: str) -> datetime | None:
    try:
        posted = date.fromisoformat(posted_at[:10])
    except ValueError:
        return None
    for match in _DEADLINE.finditer(title):
        opens_bracket = title[: match.start()].rstrip().endswith(("(", "["))
        if not (opens_bracket or match["until"]):
            continue
        month, day = int(match["month"]), int(match["day"])
        year = int(match["year"]) if match["year"] else posted.year + (month < posted.month)
        try:
            closes = date(year, month, day)
            clock = time(int(match["hour"]), int(match["minute"])) if match["hour"] else time(23, 59)
        except ValueError:
            return None
        if match["weekday"] and "월화수목금토일"[closes.weekday()] != match["weekday"]:
            return None
        return datetime.combine(closes, clock, KST)
    return None


def verification_path() -> Path:
    return Path(os.getenv("CP_NOTICE_VERIFIED") or default_path().with_name("notice_verification.json"))


def load_verification() -> dict[str, dict]:
    try:
        return json.loads(verification_path().read_text(encoding="utf-8"))["notices"]
    except (OSError, ValueError, KeyError):
        return {}


BODY_METHOD = "title+body-date"


def _body_deadline(notice, checked: dict[str, dict]) -> datetime | None:
    """A title without a date: the body deadline, only if the source page check confirmed that same date."""
    record = checked.get(notice.url) or {}
    if not (notice.deadline and record.get("ok") and record.get("method") == BODY_METHOD):
        return None
    if record.get("deadline") != notice.deadline:
        return None
    return datetime.combine(date.fromisoformat(notice.deadline), time(23, 59), KST)


def candidates(now: datetime, store: NoticeStore | None = None, checked: dict[str, dict] | None = None) -> list[dict]:
    """Rules 1-3. Newest copy of each title only. `checked` (the verification file) admits body deadlines."""
    out: dict[str, dict] = {}
    for notice in (store or NoticeStore()).recent(200):
        kind = category(notice.title)
        closes = title_deadline(notice.title, notice.posted_at) or _body_deadline(notice, checked or {})
        if kind is None or closes is None or closes < now:
            continue
        if urlsplit(notice.url).hostname not in OFFICIAL_HOSTS:
            continue
        out.setdefault(
            "".join(notice.title.split()),
            {
                "id": notice.id,
                "category": kind,
                "title": notice.title,
                "url": notice.url,
                "postedAt": notice.posted_at,
                "deadline": closes.isoformat(),
                "excerpt": notice.excerpt or "",
            },
        )
    return sorted(out.values(), key=lambda item: item["deadline"])


def verified(interests: list[str], now: datetime | None = None, store: NoticeStore | None = None) -> dict:
    checked = load_verification()
    school, opportunities = [], []
    for item in candidates(now or datetime.now(KST), store, checked):
        record = checked.get(item["url"])
        if (
            not record
            or not record.get("ok")
            or record.get("deadline") not in (item["deadline"], item["deadline"][:10])
        ):
            continue
        excerpt = item.pop("excerpt")
        item["checkedAt"] = record["checkedAt"]
        if item["category"] == "opportunity":
            tags = relevance.topic_tags(item["title"], excerpt)
            item["matchedInterests"] = [i for i in interests if i in tags]
            opportunities.append(item)
        else:
            school.append(item)
    opportunities.sort(key=lambda item: (not item["matchedInterests"], item["deadline"]))
    return {"school": school, "opportunities": opportunities}
