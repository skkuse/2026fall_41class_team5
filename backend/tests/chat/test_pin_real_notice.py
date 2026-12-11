"""PAGE-REVIEW N2: pinning an answer that cites a real notice pins that notice's own home card
(same title, deadline and source), not a demo card titled with the question."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.crawl import store  # noqa: E402

from app.contracts import chat as C  # noqa: E402
from app.features.briefing.service import Service as BriefingService  # noqa: E402
from app.features.chat.service import Service  # noqa: E402
from app.features.notices.repo import REAL_ID_OFFSET, NoticeStore  # noqa: E402

URL = "https://www.skku.edu/skku/campus/skk_comm/notice01.do?mode=view&articleNo=1"


def test_pin_uses_the_cited_real_notice(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_FAKE_TODAY", "2026-12-08")
    monkeypatch.setenv("CP_DB", str(tmp_path / "app.db"))
    db = store.open_db(tmp_path / "notices.db")
    store.upsert(
        db,
        {
            "source_id": "skku_notice",
            "url": URL,
            "title": "2027학년도 1학기 대계열 학과진입 안내",
            "posted_at": "2026-12-02",
            "body": "1차 신청기간: 2026. 12. 14.(월) 10:00∼12. 18.(금) 18:00까지",
            "deadline": None,
            "deadline_certain": 0,
        },
        "n",
    )
    db.close()
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    notice = NoticeStore().by_url(URL)
    assert notice.deadline == "2026-12-18"

    async def agent(user_id, session_id, question):
        yield C.DeltaEvent(text="학과진입 마감은 2026-12-18이에요 [1].")
        yield C.DoneEvent(
            chatId=0, status="answered", sources=[C.Source(title=notice.title, url=URL)], deadline="2026-12-18"
        )

    chat = Service(db_path=str(tmp_path / "app.db"), agent=agent)

    async def go():
        return [e async for e in chat.ask("u", "s", "학과진입 신청은 어떻게 해?")]

    chat_id = asyncio.run(go())[-1].chatId
    briefing = BriefingService()
    pinned = chat.pin_to_briefing("u", chat_id, briefing)
    assert pinned.briefingId == REAL_ID_OFFSET + notice.id
    rows = {r["briefing_id"]: r for r in briefing.repo.notices("u")}
    card = rows[pinned.briefingId]
    assert card["pinned"] and card["title"] == notice.title and card["source_url"] == URL
    assert card["deadline"] == "2026-12-18"
    cards = briefing.today("u").briefings  # the home API ranks it like any card (no missing fields)
    assert any(c.briefingId == pinned.briefingId and c.isPinned for c in cards)
    # A pinned notice outside the student's relevance filter (e.g. another department's) still stays on the home.
    from app.features.briefing import real_notices

    monkeypatch.setattr(real_notices, "relevance_fields", lambda *a, **k: None)
    cards = briefing.today("u").briefings
    assert any(c.briefingId == pinned.briefingId and c.isPinned for c in cards)
