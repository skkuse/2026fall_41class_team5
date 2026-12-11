"""Real GuideService: cards from YAML seed files, checklist persisted in SQLite (CP_DB).

Seed dir: CP_GUIDE_CARDS_DIR or ./cards next to this file. (Spec asked for backend/config/guide_cards,
which is P1-owned; see docs/worklogs/p3/guide-chat.md.)
"""

import os
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from app.contracts import guide as G
from app.errors import ApiError
from app.fakes import state as clock  # time helpers only (KST now/day offsets)

from .store import ChecklistStore

DEFAULT_DIR = Path(__file__).parent / "cards"


def _load(directory: Path) -> list[dict]:
    cards = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.yaml"))]
    ids = [c["cardId"] for c in cards]
    if len(set(ids)) != len(ids):
        raise RuntimeError("duplicate guide cardId in seed files")
    return cards


class Service:
    def __init__(self, db_path: str | None = None, cards_dir: str | None = None):
        directory = Path(cards_dir or os.getenv("CP_GUIDE_CARDS_DIR") or DEFAULT_DIR)
        self._cards = _load(directory)
        self._items = {i["itemId"]: i for c in self._cards for i in c.get("checklist") or []}
        self._store = ChecklistStore(db_path or os.getenv("CP_DB") or ":memory:")

    @staticmethod
    def _updated_at(card: dict) -> str:
        return (
            (datetime.now(clock.KST) - timedelta(days=card.get("updatedDaysAgo", 0))).replace(microsecond=0).isoformat()
        )

    def _summary(self, c: dict) -> dict:
        return dict(
            cardId=c["cardId"],
            category=c["category"],
            title=c["title"],
            status=c["status"],
            updatedAt=self._updated_at(c),
        )

    def categories(self, user_id):
        return G.GuideCategories(categories=sorted({c["category"] for c in self._cards}))

    def cards(self, user_id, category):
        return G.GuideCardList(
            cards=[G.GuideCardSummary(**self._summary(c)) for c in self._cards if category in (None, "", c["category"])]
        )

    def card(self, user_id, card_id):
        for c in self._cards:
            if c["cardId"] == card_id:
                return G.GuideCardDetail(
                    **self._summary(c),
                    body=c["body"].strip(),
                    sourceUrls=c.get("sourceUrls") or [],
                    checkedAt=clock.now_iso(),
                    changeSummary=c.get("changeSummary"),
                )
        raise ApiError(404, "NOT_FOUND", "가이드 카드를 찾을 수 없어요.")

    def checklist(self, user_id):
        states = self._store.states(user_id)
        return G.Checklist(
            items=[
                G.ChecklistItem(
                    itemId=i["itemId"],
                    title=i["title"],
                    deadline=clock.day_offset(i["dueInDays"]) if i.get("dueInDays") is not None else None,
                    done=states.get(i["itemId"], (False, ""))[0],
                )
                for i in sorted(self._items.values(), key=lambda x: x["itemId"])
            ]
        )

    def update_item(self, user_id, item_id, req):
        if item_id not in self._items:
            raise ApiError(404, "NOT_FOUND", "체크리스트 항목을 찾을 수 없어요.")
        done, last = self._store.states(user_id).get(item_id, (False, ""))
        applied = req.changedAt >= last  # last-write-wins; stale offline edits are reported, not applied
        if applied:
            self._store.set(user_id, item_id, req.done, req.changedAt)
            done, last = req.done, req.changedAt
        return G.ChecklistUpdateResponse(itemId=item_id, done=done, applied=applied, updatedAt=last or clock.now_iso())
