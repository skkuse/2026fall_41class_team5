"""FakeTimetableService: three fixed plans. Real rules (conflict/credits/graduation) belong to P5.

Triggers: freeDays with all 5 days -> infeasible; enrolled user without completed courses
-> 409 COMPLETED_COURSES_REQUIRED; request containing "504" -> 504 TIMEOUT.
"""

from app.contracts import timetable as T
from app.contracts.common import FieldError, Slot
from app.errors import ApiError

from . import state


def _c(cid, code, name, credits, cat, slots, reason, review=None):
    return T.TimetableCourse(
        courseId=cid,
        courseCode=code,
        section="41",
        courseName=name,
        credits=credits,
        category=cat,
        schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in slots],
        classroom="제1공학관 21101",
        reason=reason,
        reviewSummary=review,
    )


REVIEW = T.ReviewSummary(
    summary="과제는 많지만 배우는 것이 많다는 평이 다수예요.",
    pros=["설명이 체계적이에요", "프로젝트 경험"],
    cons=["과제 분량이 많아요"],
    workload="주 6~8시간",
    reviewCount=12,
)
AI = _c(
    "DEMO-AI",
    "SWE3011",
    "인공지능개론",
    3,
    "전공선택",
    [("MON", 1, 1), ("WED", 1, 1)],
    "관심 주제 '인공지능'과 개요가 일치해요",
    REVIEW,
)
SE = _c(
    "DEMO-SE",
    "SWE3002",
    "소프트웨어공학개론",
    3,
    "전공필수",
    [("TUE", 2, 2), ("THU", 2, 2)],
    "이번 학기 권장 과목이에요",
)
DS = _c(
    "DEMO-DS",
    "SWE2015",
    "자료구조개론",
    3,
    "전공필수",
    [("MON", 4, 4), ("WED", 4, 4)],
    "남은 필수 과목이에요",
)
ENG = _c(
    "DEMO-EN",
    "GEC1002",
    "대학영어",
    3,
    "교양필수",
    [("TUE", 5, 5), ("THU", 5, 5)],
    "부족한 교양 이수구분을 채워요",
)
WR = _c(
    "DEMO-WR",
    "GEC1001",
    "글쓰기",
    3,
    "교양필수",
    [("TUE", 1, 1), ("THU", 1, 1)],
    "부족한 교양 이수구분을 채워요",
)
GRAD = [
    T.GraduationCategory(category="전공필수", required=24, completed=3, planned=6),
    T.GraduationCategory(category="교양필수", required=12, completed=0, planned=3),
]
PLANS = {
    7001: T.TimetablePlan(
        timetableId=7001,
        totalCredits=12,
        reason="12학점 · 금요일 공강 · 등교 4일",
        courses=[AI, SE, DS, ENG],
        graduationStatus=GRAD,
    ),
    7002: T.TimetablePlan(
        timetableId=7002,
        totalCredits=12,
        reason="12학점 · 금요일 공강 · 점심시간 확보",
        courses=[AI, SE, DS, WR],
        graduationStatus=GRAD,
    ),
    7003: T.TimetablePlan(
        timetableId=7003,
        totalCredits=9,
        reason="9학점 · 금요일 공강 · 부담 적은 구성",
        courses=[SE, DS, ENG],
        graduationStatus=GRAD,
    ),
}


class FakeTimetableService:
    def generate(self, user_id, req):
        s = state.get(user_id)
        if "504" in req.request:
            raise ApiError(504, "TIMEOUT", "시간표를 만드는 데 시간이 너무 오래 걸려요.", retryable=True)
        if s.profile.get("studentType") == "enrolled" and not s.completed:
            raise ApiError(409, "COMPLETED_COURSES_REQUIRED", "이수 내역을 먼저 등록해 주세요.")
        if not (s.profile.get("residence") or req.residence):
            raise ApiError(
                400,
                "VALIDATION_ERROR",
                "통학 여부를 알려 주세요.",
                fields=[FieldError(field="residence", message="통학 또는 기숙사를 선택해 주세요.")],
            )
        if req.residence:
            s.profile["residence"] = req.residence
        c = req.conditions
        parsed = T.ParsedConditions(
            interests=["ai_data"] if "AI" in req.request else [],
            freeDays=c.freeDays or (["FRI"] if "금요일" in req.request else []),
            minCredits=c.minCredits or 9,
            maxCredits=c.maxCredits or 18,
            keepLunch=c.keepLunch,
            avoidSlots=c.avoidSlots,
            notes=([] if req.request else ["자연어 요청이 비어 있어 선택한 조건만 반영했어요."])
            + ["시연용 데이터로 만든 시간표예요. (source: synthetic)"],
        )
        if len(parsed.freeDays) >= 5:
            return T.TimetableResponse(
                status="infeasible",
                parsedConditions=parsed,
                failure=T.Failure(
                    conflicts=[
                        T.Conflict(
                            conditions=["freeDays", "minCredits"],
                            detail="모든 요일이 공강이면 최소 학점을 채울 수 없어요.",
                        )
                    ],
                    suggestions=[
                        T.Suggestion(
                            text="공강 요일을 4일 이하로 줄여 보세요", change={"freeDays": ["MON", "TUE", "WED", "THU"]}
                        )
                    ],
                ),
            )
        return T.TimetableResponse(status="ok", parsedConditions=parsed, plans=list(PLANS.values()))

    def save(self, user_id, timetable_id, req):
        plan = PLANS.get(timetable_id)
        if not plan:
            raise ApiError(404, "NOT_FOUND", "시간표를 찾을 수 없어요.")
        s = state.get(user_id)
        if s.saved_timetables and req.mode is None:
            raise ApiError(409, "SAVED_TIMETABLE_EXISTS", "이미 저장한 시간표가 있어요. 덮어쓸까요, 추가할까요?")
        if req.mode == "overwrite":
            s.saved_timetables = []
        saved_at = state.now_iso()
        s.saved_timetables.append(
            {
                "timetableId": timetable_id,
                "semester": "2027-1",
                "totalCredits": plan.totalCredits,
                "courseCodes": [f"{c.courseCode}-{c.section}" for c in plan.courses],
                "createdAt": saved_at,
            }
        )
        return T.SaveResponse(timetableId=timetable_id, isSaved=True, savedAt=saved_at)

    def saved(self, user_id):
        return T.SavedTimetables(
            timetables=[T.SavedTimetable.model_validate(t) for t in state.get(user_id).saved_timetables]
        )
