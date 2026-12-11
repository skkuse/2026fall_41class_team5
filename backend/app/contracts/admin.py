"""DG-2 MOCK admin contract. Source: SDD 6.15 / Table 6.5 + examples. Seeded data; nothing is crawled."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .common import ApiModel, ClubDivision, IsoDate

HttpUrl = Annotated[str, StringConstraints(pattern=r"^https?://\S+$", max_length=500)]
CrawlType = Literal["notice_board", "academic_calendar", "web_page"]
Interval = Literal["1h", "6h", "12h", "24h"]


class CrawlTarget(ApiModel):
    targetId: int
    name: str
    url: str
    type: CrawlType
    interval: Interval
    active: bool
    lastRunAt: str | None = None
    lastStatus: Literal["success", "failed"] | None = None
    lastError: str | None = None


class CrawlTargetList(ApiModel):
    targets: list[CrawlTarget]
    mock: bool = True


class CrawlTargetCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    url: HttpUrl
    type: CrawlType
    interval: Interval


class CrawlTargetCreated(ApiModel):
    targetId: int


class CrawlRunRequest(ApiModel):
    targetId: int


class CrawlRunResponse(ApiModel):
    runId: int


class ReviewSource(ApiModel):
    title: str
    url: str
    postedAt: str | None = None


class ReviewCase(ApiModel):
    caseId: int
    chatId: int
    reason: Literal["down_rating", "held"]
    question: str
    answer: str
    sources: list[ReviewSource]
    verifyResult: str
    createdAt: str
    status: Literal["pending", "done"]
    result: Literal["add_knowledge", "fix_prompt", "no_issue"] | None = None
    note: str | None = None


class ReviewCaseList(ApiModel):
    cases: list[ReviewCase]
    mock: bool = True


class ReviewResultRequest(ApiModel):
    result: Literal["add_knowledge", "fix_prompt", "no_issue"]
    note: str = Field(default="", max_length=500)
    addedSources: list[str] = Field(default_factory=list, max_length=10)


class ReviewResultResponse(ApiModel):
    caseId: int
    status: Literal["done"] = "done"
    reviewedAt: str
    reindexRunId: int | None = None


class AdminActivityBase(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    category: Literal["club", "external"]
    division: ClubDivision | None = None
    campus: Literal["humanities", "natural"] | None = None
    description: str = Field(default="", max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    meetingInfo: str | None = None
    recruitStart: IsoDate | None = None
    recruitEnd: IsoDate | None = None
    applyUrl: str | None = None
    source: str | None = None


class AdminActivityCreate(AdminActivityBase):
    @model_validator(mode="after")
    def _club_needs_division(self):
        if self.category == "club" and self.division is None:
            raise ValueError("club activities need a division")
        return self


class AdminActivity(AdminActivityBase):
    activityId: int
    updatedAt: str


class AdminActivityList(ApiModel):
    activities: list[AdminActivity]
    mock: bool = True


class AdminActivityUpdate(ApiModel):
    """All fields optional (PUT with partial body, SDD example `{"recruitEnd": ...}`)."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    category: Literal["club", "external"] | None = None
    division: ClubDivision | None = None
    campus: Literal["humanities", "natural"] | None = None
    description: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=10)
    meetingInfo: str | None = None
    recruitStart: IsoDate | None = None
    recruitEnd: IsoDate | None = None
    applyUrl: str | None = None
    source: str | None = None


class AdminActivityCreated(ApiModel):
    activityId: int


class AdminActivityUpdated(ApiModel):
    activityId: int
    updatedAt: str


class GraduationRuleSave(ApiModel):
    department: str
    admissionYear: int
    totalCredits: int
    categoryCredits: dict[str, int]
    requiredCourses: list[str]
    recommendedCourses: dict[str, list[str]]
    sourceUrl: str


class GraduationRule(GraduationRuleSave):
    ruleId: int
    updatedAt: str
    mock: bool = True


class GraduationRuleSaved(ApiModel):
    ruleId: int
    updatedAt: str
