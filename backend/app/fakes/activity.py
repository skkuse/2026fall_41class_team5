"""FakeActivityService. Preference model here is a toy: divisions +0.6, feedback shifts rank."""

from app.contracts import activity as A
from app.errors import ApiError
from app.features.activity import catalog

from . import state

# (id, name, category, division, campus, recruit offset|None, description)
ACTS = [
    (88, "AI 연구 동아리", "club", "science_tech", "natural", 8, "매주 논문을 읽고 작은 프로젝트를 만들어요."),
    (89, "캠퍼스 해커톤", "external", None, "both", 5, "일상의 문제를 서비스로 만드는 팀 대회예요."),
    (90, "글로벌 버디", "extracurricular", None, "both", 10, "교환학생과 언어·문화를 나눠요."),
    (91, "무대 위의 우리", "club", "performing_arts", "humanities", 14, "연극 동아리예요."),
    (92, "교내 해커톤 서포터즈", "student_council", None, "natural", None, "행사 운영을 돕는 학생회 활동이에요."),
    (93, "로봇 제작 동아리", "club", "science_tech", "natural", None, "상시 모집 중인 로봇 동아리예요."),
]


def _rows():
    return [
        *ACTS,
        *(
            (
                row["id"],
                row["name"],
                row["category"],
                row["division"],
                row["campus"],
                row["end_offset"],
                row["description"],
            )
            for row in catalog.demo_rows()
        ),
    ]


def _start(end: int | None, seed: dict | None) -> str | None:
    offset = seed["start_offset"] if seed is not None else (-3 if end is not None else None)
    return state.day_offset(offset) if offset is not None else None


class FakeActivityService:
    def _card(self, row, s):
        aid, name, cat, div, campus, off, _ = row
        fb = s.feedback.get(aid)
        if div and div in s.divisions:
            reason = f"관심 분과: {div}"
        elif off is not None and off <= 7:
            reason = f"모집 마감 D-{off}"
        else:
            reason = "같은 학과 신입생이 많이 저장함"
        seed = catalog.demo_row(aid)
        return A.ActivityCard(
            activityId=aid,
            name=name,
            category=cat,
            division=div,
            campus=campus,
            reason=reason,
            recruitStart=_start(off, seed),
            recruitEnd=state.day_offset(off) if off is not None else None,
            isSaved=fb == "save",
            needsCheck=seed["needs_check"] if seed is not None else aid == 92,
        )

    def recommendations(self, user_id, category, division):
        s = state.get(user_id)
        if category not in ("all", "club", "extracurricular", "student_council", "external"):
            raise ApiError(400, "VALIDATION_ERROR", "알 수 없는 분류예요.")
        needs = not s.divisions
        rows = [
            r
            for r in _rows()
            if s.feedback.get(r[0]) not in ("not_interested", "participate")
            and (r[5] is None or r[5] >= 0)
            and category in ("all", r[2])
            and (division is None or r[3] == division)
            and not (needs and r[2] == "club")
        ]

        def score(r):
            return (r[3] in s.divisions) * 2 + (s.feedback.get(r[0]) == "save") * 0.5 - (r[5] or 99) / 100

        rows.sort(key=score, reverse=True)
        return A.ActivityRecommendations(
            activities=[self._card(r, s) for r in rows], needsClubDivisions=needs, generatedAt=state.now_iso()
        )

    def feedback(self, user_id, activity_id, req):
        row = next((r for r in _rows() if r[0] == activity_id), None)
        if row is None:
            raise ApiError(404, "NOT_FOUND", "활동을 찾을 수 없어요.")
        state.get(user_id).feedback[activity_id] = req.type
        return A.FeedbackResponse(
            activityId=activity_id,
            type=req.type,
            preferenceUpdated=True,
            alertRegistered=req.type == "save" and row[5] is not None,
        )

    def save_divisions(self, user_id, req):
        s = state.get(user_id)
        s.divisions = list(dict.fromkeys(req.divisions))
        return A.ClubDivisionsResponse(divisions=s.divisions, preferenceInitialized=True)

    def detail(self, user_id, activity_id):
        row = next((r for r in _rows() if r[0] == activity_id), None)
        if not row:
            raise ApiError(404, "NOT_FOUND", "활동을 찾을 수 없어요.")
        aid, name, cat, div, campus, off, desc = row
        seed = catalog.demo_row(aid)
        return A.ActivityDetail(
            activityId=aid,
            name=name,
            category=cat,
            division=div,
            campus=campus,
            description=desc,
            meetingInfo=seed["meeting"]
            if seed is not None
            else ("학생회관 301호, 목요일 18시" if cat == "club" else None),
            recruitStart=_start(off, seed),
            recruitEnd=state.day_offset(off) if off is not None else None,
            applyUrl=seed["apply_url"] if seed is not None else "https://www.instagram.com/skku_demo",
            myFeedback=state.get(user_id).feedback.get(aid),
        )

    def history(self, user_id):
        s = state.get(user_id)
        by_id = {r[0]: r for r in _rows()}
        return A.ActivityHistory(
            participated=[
                A.ParticipatedItem(activityId=i, name=by_id[i][1], at=state.today().isoformat())
                for i, t in s.feedback.items()
                if t == "participate" and i in by_id
            ],
            saved=[
                A.SavedItem(
                    activityId=i,
                    name=by_id[i][1],
                    recruitEnd=state.day_offset(by_id[i][5]) if by_id[i][5] is not None else None,
                )
                for i, t in s.feedback.items()
                if t == "save" and i in by_id
            ],
        )
