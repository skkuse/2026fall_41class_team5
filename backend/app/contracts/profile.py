"""Onboarding, profile, completed courses. Source: SDD 6.9.

DG-1 (decided): 4-step onboarding per SRS FR-COM-05 / Table 3.3. SDD 6.9 name/studentId fields are not collected.
"""

from typing import Literal

from pydantic import Field

from .common import ApiModel, ClubDivision, IsoDate

StudentType = Literal["freshman", "enrolled"]
Residence = Literal["commute", "dorm"]


class UserMe(ApiModel):
    userId: str
    role: Literal["student", "admin"] = "student"
    onboardingDone: bool


class Departments(ApiModel):
    departments: list[str]


Gender = Literal["female", "male", "other", "undisclosed"]
THIS_YEAR = 2026  # demo clock; fakes/real use datetime for validation


class OnboardingAnswers(ApiModel):
    """DG-1: SRS FR-COM-05 / Table 3.3, 4 steps. Option ids: contracts/onboarding-options.json"""

    department: str | None = None  # step 1 (required to finish)
    admissionYear: int | None = Field(default=None, ge=2000, le=2100)  # step 1 (required)
    age: int | None = Field(default=None, ge=15, le=100)  # step 1 optional
    gender: Gender | None = None  # step 1 optional
    residence: Residence | None = None  # step 2 (required)
    commuteMinutes: int | None = Field(default=None, ge=0, le=180)  # step 2
    hobbies: list[str] = []  # step 3
    interests: list[str] = []  # step 3 (>=1 at completion): topic codes
    goals: list[str] = []  # step 4 selections
    goalText: str | None = Field(default=None, max_length=100)  # step 4 free text


class OnboardingDraft(ApiModel):
    step: int = Field(ge=1, le=4)
    answers: OnboardingAnswers


class OnboardingDraftSaved(ApiModel):
    savedStep: int


class OnboardingCompleteRequest(ApiModel):
    department: str = Field(min_length=1)
    admissionYear: int = Field(ge=2000, le=2100)
    age: int | None = Field(default=None, ge=15, le=100)
    gender: Gender | None = None
    residence: Residence
    commuteMinutes: int | None = Field(default=None, ge=0, le=180)
    hobbies: list[str] = []
    interests: list[str] = Field(min_length=1)
    goals: list[str] = []
    goalText: str | None = Field(default=None, max_length=100)


class OnboardingCompleteResponse(ApiModel):
    onboardingDone: bool
    admissionYear: int
    studentType: StudentType
    hasCompletedCourses: bool
    firstPickStatus: Literal["ready", "fallback"]


class Profile(ApiModel):
    department: str
    admissionYear: int
    studentType: StudentType
    age: int | None = None
    gender: Gender | None = None
    residence: Residence | None = None
    commuteMinutes: int | None = Field(default=None, ge=0, le=180)
    hobbies: list[str] = []
    interests: list[str] = []
    goals: list[str] = []
    goalText: str | None = None
    clubDivisions: list[ClubDivision] = []
    notifyOffsets: list[str] = []
    updatedAt: str


class ProfileUpdate(ApiModel):
    department: str | None = None
    admissionYear: int | None = Field(default=None, ge=2000, le=2100)
    age: int | None = Field(default=None, ge=15, le=100)
    gender: Gender | None = None
    residence: Residence | None = None
    commuteMinutes: int | None = Field(default=None, ge=0, le=180)
    hobbies: list[str] | None = None
    interests: list[str] | None = Field(default=None, min_length=1)
    goals: list[str] | None = None
    goalText: str | None = Field(default=None, max_length=100)
    notifyOffsets: list[str] | None = None


class ProfileUpdated(ApiModel):
    updatedAt: str


class LearnedInterest(ApiModel):
    """P4 contract request (2026-12-05): what Campus Pilot learned, for "Campus Pilot이 파악한 나".

    Route wiring (GET /profile/learned-interests, DELETE .../{topic}, DELETE /profile/learned-preferences -> 204)
    is P4's in routers/profile.py.
    """

    topic: str  # topic code, contracts/onboarding-options.json
    strength: float = Field(ge=-1, le=1)
    since: IsoDate


class LearnedInterestList(ApiModel):
    interests: list[LearnedInterest]


class CourseSearchItem(ApiModel):
    courseCode: str
    courseName: str
    credits: float
    category: str
    area: str


class CourseSearchResponse(ApiModel):
    courses: list[CourseSearchItem]


class CompletedCourseIn(ApiModel):
    courseCode: str
    courseName: str
    credits: float
    category: str
    area: str
    semester: str
    source: Literal["text", "pdf", "search"]


class CompletedCourse(CompletedCourseIn):
    recordId: int


class CompletedCourseList(ApiModel):
    courses: list[CompletedCourse]


class CompletedCourseSaveRequest(ApiModel):
    courses: list[CompletedCourseIn]


class CompletedCourseSaved(ApiModel):
    savedCount: int
    updatedAt: str


class ExtractTextRequest(ApiModel):
    text: str = Field(min_length=1, max_length=20000)


class ExtractRow(ApiModel):
    courseName: str
    courseCode: str
    credits: float
    category: str
    area: str
    semester: str
    needsCheck: bool


class ExtractResponse(ApiModel):
    rows: list[ExtractRow]
    needsCheckCount: int
    inProgressCount: int
    creditsMatch: bool | None = None
