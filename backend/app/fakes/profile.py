"""FakeProfileService. Demo data only (marked in /health)."""

from datetime import datetime

from app.contracts import profile as P
from app.contracts.common import FieldError
from app.errors import ApiError
from app.features.profile.departments import department_names, validate_department
from app.features.profile.validation import profile_changes

from . import state

COURSES = [
    P.CourseSearchItem(courseCode="SWE2015", courseName="자료구조개론", credits=3, category="전공", area="전공코어"),
    P.CourseSearchItem(
        courseCode="SWE3002", courseName="소프트웨어공학개론", credits=3, category="전공", area="전공코어"
    ),
    P.CourseSearchItem(courseCode="GEC1001", courseName="글쓰기", credits=3, category="교양", area="기초"),
]


class FakeProfileService:
    def me(self, user_id):
        return P.UserMe(userId=user_id, onboardingDone=state.get(user_id).onboarding_done)

    def departments(self, user_id):
        return P.Departments(departments=department_names())

    def get_draft(self, user_id):
        s = state.get(user_id)
        if not s.draft:
            return P.OnboardingDraft(step=1, answers=P.OnboardingAnswers())
        return P.OnboardingDraft.model_validate(s.draft)

    def put_draft(self, user_id, draft):
        validate_department(draft.answers.department)
        state.get(user_id).draft = draft.model_dump()
        return P.OnboardingDraftSaved(savedStep=draft.step)

    def complete_onboarding(self, user_id, req):
        s = state.get(user_id)
        if s.onboarding_done and not user_id.startswith("new-"):
            raise ApiError(409, "ONBOARDING_ALREADY_DONE", "이미 온보딩을 마쳤어요.")
        validate_department(req.department)
        year = req.admissionYear
        if year > datetime.now().year:
            raise ApiError(
                400,
                "VALIDATION_ERROR",
                "입학년도를 확인해 주세요.",
                fields=[FieldError(field="admissionYear", message="입학년도가 올바르지 않아요.")],
            )
        student_type = "freshman" if year >= datetime.now().year else "enrolled"
        s.profile |= {
            **req.model_dump(exclude={"admissionYear"}),
            "admissionYear": year,
            "studentType": student_type,
            "updatedAt": state.now_iso(),
        }
        s.onboarding_done, s.draft = True, None
        return P.OnboardingCompleteResponse(
            onboardingDone=True,
            admissionYear=year,
            studentType=student_type,
            hasCompletedCourses=bool(s.completed),
            firstPickStatus="ready",
        )

    def get_profile(self, user_id):
        s = state.get(user_id)
        if not s.onboarding_done:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")
        return P.Profile.model_validate(s.profile | {"clubDivisions": s.divisions})

    def update_profile(self, user_id, req):
        s = state.get(user_id)
        if not s.onboarding_done:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")
        s.profile |= profile_changes(req) | {"updatedAt": state.now_iso()}
        if s.profile["residence"] == "dorm":
            s.profile["commuteMinutes"] = None
        return P.ProfileUpdated(updatedAt=s.profile["updatedAt"])

    def search_courses(self, user_id, q):
        q = q.strip().lower()
        hits = [c for c in COURSES if q in c.courseName.lower() or q in c.courseCode.lower()]
        return P.CourseSearchResponse(courses=hits)

    def extract_text(self, user_id, text):
        rows = [
            P.ExtractRow(
                courseName=c.courseName,
                courseCode=c.courseCode,
                credits=c.credits,
                category=c.category,
                area=c.area,
                semester="2026-1",
                needsCheck=False,
            )
            for c in COURSES
            if c.courseName in text or c.courseCode in text
        ]
        return P.ExtractResponse(rows=rows, needsCheckCount=0, inProgressCount=0, creditsMatch=None)

    def extract_pdf(self, user_id, data):
        if not data.startswith(b"%PDF"):
            raise ApiError(415, "UNSUPPORTED_FILE_TYPE", "PDF 파일만 올릴 수 있어요.")
        rows = self.extract_text(user_id, " ".join(c.courseName for c in COURSES)).rows
        return P.ExtractResponse(rows=rows, needsCheckCount=0, inProgressCount=1, creditsMatch=True)

    def list_completed(self, user_id):
        return P.CompletedCourseList(
            courses=[P.CompletedCourse.model_validate(c) for c in state.get(user_id).completed]
        )

    def save_completed(self, user_id, req):
        seen = set()
        for i, c in enumerate(req.courses):
            key = (c.courseCode, c.semester)
            if key in seen:
                raise ApiError(
                    409,
                    "DUPLICATE_COURSE",
                    "같은 학기에 같은 과목이 있어요.",
                    fields=[FieldError(field=f"courses[{i}]", message="중복 과목")],
                )
            seen.add(key)
        s = state.get(user_id)
        s.completed = [c.model_dump() | {"recordId": 300 + i} for i, c in enumerate(req.courses)]
        return P.CompletedCourseSaved(savedCount=len(s.completed), updatedAt=state.now_iso())
