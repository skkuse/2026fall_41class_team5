"""Activities (F4). Source: SDD 6.12; plan adds isSaved/needsCheck.

Feedback type uses SDD names (`not_interested`). `unsave`/`skip` are NOT included until
the F4 participation-record decision is confirmed (plan "결정 대기").
"""

from typing import Literal

from pydantic import Field

from .common import ApiModel, ClubDivision, IsoDate

ActivityCategory = Literal["club", "extracurricular", "student_council", "external"]
Campus = Literal["humanities", "natural", "both"]


class ActivityCard(ApiModel):
    activityId: int
    name: str
    category: ActivityCategory
    division: ClubDivision | None = None
    campus: Campus
    reason: str
    recruitStart: IsoDate | None = None
    recruitEnd: IsoDate | None = None  # null -> "상시 모집"
    isSaved: bool = False
    needsCheck: bool = False


class ActivityRecommendations(ApiModel):
    activities: list[ActivityCard]
    needsClubDivisions: bool
    generatedAt: str


class FeedbackRequest(ApiModel):
    type: Literal["participate", "not_interested", "save"]


class FeedbackResponse(ApiModel):
    activityId: int
    type: Literal["participate", "not_interested", "save"]
    preferenceUpdated: bool
    alertRegistered: bool


class ClubDivisionsRequest(ApiModel):
    divisions: list[ClubDivision] = Field(min_length=1, max_length=9)


class ClubDivisionsResponse(ApiModel):
    divisions: list[ClubDivision]
    preferenceInitialized: bool


class ActivityDetail(ApiModel):
    activityId: int
    name: str
    category: ActivityCategory
    division: ClubDivision | None = None
    campus: Campus
    description: str
    meetingInfo: str | None = None
    recruitStart: IsoDate | None = None
    recruitEnd: IsoDate | None = None
    applyUrl: str | None = None
    myFeedback: Literal["participate", "not_interested", "save"] | None = None


class ParticipatedItem(ApiModel):
    activityId: int
    name: str
    at: IsoDate


class SavedItem(ApiModel):
    activityId: int
    name: str
    recruitEnd: IsoDate | None = None


class ActivityHistory(ApiModel):
    participated: list[ParticipatedItem]
    saved: list[SavedItem]
