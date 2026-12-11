"""Timetable (F5). Source: SDD 6.13; plan: "HH:MM" slots, maxExamRatio/maxWeeklyHours/notes,
suggestions[].change, reviewSummary. Rules (conflict/credits/graduation) are decided by CODE (CON-005).
"""

from typing import Any, Literal

from pydantic import Field

from .common import ApiModel, Day, Slot
from .profile import Residence


class Conditions(ApiModel):
    """User-selected conditions. They override anything parsed from natural language."""

    minCredits: float | None = Field(default=None, ge=0, le=24)
    maxCredits: float | None = Field(default=None, ge=0, le=24)
    freeDays: list[Day] = []
    keepLunch: bool = False
    avoidSlots: list[Slot] = []


class TimetableRequest(ApiModel):
    semester: str = Field(pattern=r"^\d{4}-[12]$")
    request: str = Field(default="", max_length=500)
    conditions: Conditions = Field(default_factory=Conditions)
    residence: Residence | None = None
    commuteMinutes: int | None = Field(default=None, ge=0, le=180)


class ParsedConditions(ApiModel):
    interests: list[str] = []
    freeDays: list[Day] = []
    minCredits: float | None = None
    maxCredits: float | None = None
    keepLunch: bool = False
    avoidSlots: list[Slot] = []
    maxExamRatio: float | None = None
    maxWeeklyHours: float | None = None
    notes: list[str] = []  # e.g. request parts that could not be applied


class ReviewSummary(ApiModel):
    summary: str
    pros: list[str]
    cons: list[str]
    workload: str
    reviewCount: int  # UI label: "AI 요약 · 후기 N개". Raw reviews are never exposed.


class TimetableCourse(ApiModel):
    courseId: str
    courseCode: str
    section: str
    courseName: str
    credits: float
    category: str
    schedule: list[Slot]
    classroom: str | None = None
    reason: str
    reviewSummary: ReviewSummary | None = None


class GraduationCategory(ApiModel):
    category: str
    required: float
    completed: float
    planned: float


class TimetablePlan(ApiModel):
    timetableId: int
    totalCredits: float
    reason: str
    courses: list[TimetableCourse]
    graduationStatus: list[GraduationCategory]


class Conflict(ApiModel):
    conditions: list[str]
    detail: str


class Suggestion(ApiModel):
    text: str
    change: dict[str, Any]  # condition patch the UI applies on button press


class Failure(ApiModel):
    conflicts: list[Conflict]
    suggestions: list[Suggestion]


class TimetableResponse(ApiModel):
    status: Literal["ok", "infeasible"]
    parsedConditions: ParsedConditions
    plans: list[TimetablePlan] = Field(default_factory=list, max_length=3)
    failure: Failure | None = None


class SaveRequest(ApiModel):
    mode: Literal["overwrite", "append"] | None = None


class SaveResponse(ApiModel):
    timetableId: int
    isSaved: bool
    savedAt: str


class SavedTimetable(ApiModel):
    timetableId: int
    semester: str
    totalCredits: float
    courseCodes: list[str]
    createdAt: str


class SavedTimetables(ApiModel):
    timetables: list[SavedTimetable]


class CourseChange(ApiModel):
    courseId: str
    type: Literal["time_changed", "closed"]
    detail: str
