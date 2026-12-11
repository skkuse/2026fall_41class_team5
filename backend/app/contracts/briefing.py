"""Today's Pick. Source: SDD 6.10.1-6.10.2, plan F3."""

from pydantic import Field

from .common import ApiModel, IsoDate


class BriefingCard(ApiModel):
    briefingId: int
    title: str
    summary: str
    sourceUrl: str | None = None
    reason: str
    isPinned: bool
    guideCardId: int | None = None
    deadline: IsoDate | None = None
    dday: int | None = None  # KST-based, null if no/uncertain deadline
    deadlineCertain: bool
    # P2 contract request (2026-12-05): provenance label and original dates, all optional (additive).
    source: str | None = Field(
        default=None, pattern=r"^(synthetic|real:[a-z0-9][a-z0-9_.-]*)$"
    )  # synthetic | real:<id>
    postedAt: IsoDate | None = None  # notice's own posting date
    collectedAt: IsoDate | None = None  # when the crawler fetched it
    updatedAt: IsoDate | None = None  # last change seen by the crawler


class BriefingToday(ApiModel):
    briefDate: IsoDate
    isStale: bool
    briefings: list[BriefingCard]  # max 10, server order is final


class PinRequest(ApiModel):
    pinned: bool


class PinResponse(ApiModel):
    briefingId: int
    isPinned: bool
    alertOffsets: list[str]
