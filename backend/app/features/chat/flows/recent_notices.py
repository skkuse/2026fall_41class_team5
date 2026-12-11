"""Notices by posted date: "오늘 올라온 공지 있어?", "일주일동안 올라온 공지 알려줘".

Rules only. The window is read from the question and compared with `posted_at` in the local notices DB; the same
title posted on two boards is listed once. Follow-ups: a board ("장학 공지만"), a number ("2번 자세히", answered by
the notice flow) and the deadline / route of the opened notice.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from app.features.notices.repo import NoticeStore

from . import notice_text as T
from .base import FlowContext, FlowReply
from .notice import _FOLLOW, NoticeFlow

SHOWN = 10
# crawl source id -> board name (backend/config/registry/sources.json "학교 공지 - ...")
BOARDS = {
    "src_11a2e76c44cc0baf": "학사",
    "src_488ecdb233df7586": "장학",
    "src_d45169d0c030aee6": "취업",
    "src_85758c1b409665f2": "채용/모집",
    "src_643b82877812e373": "행사/세미나",
    "src_41d646f3d3afdab0": "일반",
}
_BOARD = re.compile(r"학사|장학|취업|채용|모집|행사|세미나|일반")
_BOARD_ALIAS = {"채용": "채용/모집", "모집": "채용/모집", "행사": "행사/세미나", "세미나": "행사/세미나"}
_BOARD_ONLY = re.compile(r"(?:만\s*(?:보|알|골)|(?:공지|것|거)만)")
_NUMBER = re.compile(r"(\d{1,2})\s*번")
_DAYS = re.compile(r"(\d{1,2})\s*일\s*(?:간|동안|이내|치)")
_WEEK = re.compile(r"일\s*주일|1\s*주일|한\s*주|최근|요즘")


def window(text: str, today: date) -> tuple[date, date, str] | None:
    """(first day, last day, wording) of a "notices posted when?" question, else None."""
    text = text or ""
    if "공지" not in text or "마감" in text:
        return None
    if "어제" in text:
        day = today - timedelta(days=1)
        return day, day, "어제"
    if "오늘" in text:
        return today, today, "오늘"
    if "이번 주" in text or "이번주" in text:
        return today - timedelta(days=today.weekday()), today, "이번 주"
    if found := _DAYS.search(text):
        n = max(int(found[1]), 1)
        return today - timedelta(days=n - 1), today, f"최근 {n}일"
    if _WEEK.search(text):
        return today - timedelta(days=6), today, "최근 일주일"
    return None


def _board(text: str) -> str | None:
    found = _BOARD.search(text)
    return _BOARD_ALIAS.get(found[0], found[0]) if found else None


def _rows(store: NoticeStore) -> list[tuple[int, str, str, str]]:
    """(id, title, posted_at, board) newest first."""
    out = []
    for notice_id, title, posted in T.titles(store):
        notice = store.get(notice_id)
        if notice is not None:
            out.append((notice_id, title, posted[:10], BOARDS.get(notice.source_id, "기타")))
    return out


class RecentNoticesFlow:
    name = "recent_notices"

    def __init__(self, store: NoticeStore | None = None):
        self._store = store

    @property
    def store(self) -> NoticeStore:
        return self._store or NoticeStore()

    def starts(self, text: str) -> bool:
        return window(text, date.today()) is not None

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        if not self.store.available():
            return None
        asked = window(text, ctx.today)
        if asked:
            return self._list(ctx, asked, _board(text))
        if not (ctx.active and ctx.state.get("shown") is not None):
            return None
        shown = ctx.state["shown"]
        if (number := _NUMBER.search(text)) and 0 < int(number[1]) <= len(shown):
            return self._open(ctx, shown[int(number[1]) - 1])
        if (board := _board(text)) and _BOARD_ONLY.search(text):
            return self._list(ctx, ctx.state["window"], board)
        if (opened := ctx.state.get("notice_id")) is not None and _FOLLOW.search(text):
            return NoticeFlow(self.store)._follow(ctx, opened)
        return None

    def _open(self, ctx: FlowContext, notice_id: int) -> FlowReply:
        keep = {key: ctx.state[key] for key in ("shown", "window")}
        reply = NoticeFlow(self.store)._first(ctx, notice_id)
        ctx.state.update(keep)
        return reply

    def _list(self, ctx: FlowContext, asked: tuple[date, date, str], board: str | None) -> FlowReply:
        first, last, wording = asked
        rows = _rows(self.store)
        picked, seen = [], set()
        for notice_id, title, posted, name in rows:
            key = T.compact(title)
            if not first.isoformat() <= posted <= last.isoformat() or (board and name != board) or key in seen:
                continue
            seen.add(key)
            picked.append((notice_id, title, posted, name))
        shown = picked[:SHOWN]
        ctx.state.clear()
        ctx.state.update(window=asked, shown=[row[0] for row in shown])
        latest = max((row[2] for row in rows), default="없음")
        calls = {"llm": "none", "tools": ["notices.store"]}
        span = f"{first.month}/{first.day}" + ("" if first == last else f"~{last.month}/{last.day}")
        label = f"{wording}({span})" + (f" **{board}** 게시판에" if board else "")
        if not picked:
            text = f"{label} 올라온 공지는 수집분에 없어요. (수집된 최신 게시일 {latest})"
            return FlowReply(text, "answered", calls=calls)
        parts = [f"{label} 올라온 공지는 **{len(picked)}건**이에요."]
        if len(picked) > len(shown):
            parts[0] += f" 최신 {len(shown)}건만 보여드려요."
        parts.append("")
        sources = []
        for index, (notice_id, title, posted, name) in enumerate(shown, 1):
            notice = self.store.get(notice_id)
            sources.append(T.source(notice))
            link = f"[원문]({notice.url})" if T.official(notice.url) else "원문 링크 없음"
            day = date.fromisoformat(posted)
            parts.append(f"- **{index}번** {T.clip(title, 60)} · {name} · {day.month}/{day.day} · {link}")
        parts += ["", '"2번 자세히" 또는 "장학 공지만 보여줘"처럼 이어서 물어보세요.']
        return FlowReply("\n".join(parts), "answered", sources=sources, calls=calls)
