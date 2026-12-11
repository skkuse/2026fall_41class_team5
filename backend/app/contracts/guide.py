"""Living Guide. Source: SDD 6.10.3, plan F1 (changeSummary added)."""

from typing import Literal

from .common import ApiModel, IsoDate

CardStatus = Literal["ok", "needs_check"]


class GuideCategories(ApiModel):
    categories: list[str]


class GuideCardSummary(ApiModel):
    cardId: int
    category: str
    title: str
    updatedAt: str
    status: CardStatus


class GuideCardList(ApiModel):
    cards: list[GuideCardSummary]


class GuideCardDetail(GuideCardSummary):
    body: str  # Markdown, no raw HTML; [n] -> sourceUrls[n-1]
    sourceUrls: list[str]
    checkedAt: str
    changeSummary: str | None = None  # shown if updated within 7 days


class ChecklistItem(ApiModel):
    itemId: int
    title: str
    deadline: IsoDate | None = None
    done: bool


class Checklist(ApiModel):
    items: list[ChecklistItem]


class ChecklistUpdateRequest(ApiModel):
    done: bool
    changedAt: str


class ChecklistUpdateResponse(ApiModel):
    itemId: int
    done: bool
    applied: bool
    updatedAt: str
