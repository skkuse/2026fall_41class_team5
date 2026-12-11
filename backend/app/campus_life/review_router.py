"""Beta: review evidence, alternative sections and one-course swaps for generated timetables (rules only).

GET  /timetables/beta/review-evidence?ids=a,b            -> scope + review count per catalog section (search list)
GET  /timetables/beta/sections/{cid}/review-detail      -> topic-level evidence for one section
GET  /timetables/beta/plans/{tid}/courses/{cid}/alternatives -> the course's evidence + other sections of it
POST /timetables/beta/generate {…TimetableRequest, commuteAware}    -> same as /timetables/generate; commuteAware=false drops the commuter weighting
POST /timetables/beta/plans/{tid}/swap {courseId, replacementId} -> a new verified plan + what changed
Plans are owner-scoped (another user's plan id answers 404).
"""

from fastapi import APIRouter, Depends

from app.contracts import timetable as T
from app.deps import current_user
from app.errors import ApiError
from app.features.timetable import cross_major, review_swap, review_topics, store
from app.features.timetable.service import Service, _profile

router = APIRouter(prefix="/timetables/beta", tags=["timetable-review-beta"])
_MAX_IDS = 60


def _pool(user_id: str, semester: str = "2026-2"):
    department = _profile(user_id).get("department") or "소프트웨어학과"
    return Service()._pool(department, semester)[0]


def _plan_pool(user_id: str, timetable_id: int):
    """The student's department pool + every department of a 타과 course in this plan (Ask Campus cross-major)."""
    from app.contracts import timetable as T

    found = store.get_plan(user_id, timetable_id)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "시간표를 찾을 수 없어요.")
    ids = [c.courseId for c in T.TimetablePlan.model_validate_json(found[0]).courses] if found[0] != "{}" else []
    return cross_major.with_sections_of(_pool(user_id, found[1]), ids)


def _semester(user_id: str, timetable_id: int) -> str:
    found = store.get_plan(user_id, timetable_id)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "시간표를 찾을 수 없어요.")
    return found[1]


class BetaGenerate(T.TimetableRequest):
    commuteAware: bool = True  # "통학 고려": off = no attendance-day weighting for a commuter


@router.post("/generate", response_model=T.TimetableResponse)
def generate(body: BetaGenerate, user_id: str = Depends(current_user)):
    """The auto-design generate call with the commute preference switchable (the public contract is unchanged)."""
    req = T.TimetableRequest.model_validate(body.model_dump(exclude={"commuteAware"}))
    return Service().generate(user_id, req, use_commute=body.commuteAware)


@router.get("/review-evidence")
def review_evidence(ids: str, user_id: str = Depends(current_user)):
    wanted = [i for i in ids.split(",") if i][:_MAX_IDS]
    pool = review_swap.catalog_sections() or _pool(user_id)  # search spans every department
    by_id = {c.course_id: c for c in pool}
    return {"items": [review_swap.evidence(by_id[i], pool) for i in wanted if i in by_id]}


@router.get("/sections/{course_id}/review-detail")
def review_detail(course_id: str, user_id: str = Depends(current_user)):
    """One section's review evidence by topic (counts, semesters, caveats); the side panel / bottom sheet reads this."""
    pool = review_swap.catalog_sections() or _pool(user_id)
    found = next((c for c in pool if c.course_id == course_id), None)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "이 분반을 카탈로그에서 찾을 수 없어요.")
    return review_topics.detail(found, pool)


@router.get("/plans/{timetable_id}/courses/{course_id}/alternatives")
def alternatives(timetable_id: int, course_id: str, user_id: str = Depends(current_user)):
    pool = _plan_pool(user_id, timetable_id)
    return review_swap.alternatives(user_id, timetable_id, course_id, pool)


@router.post("/plans/{timetable_id}/swap", status_code=201)
def swap(timetable_id: int, body: dict, user_id: str = Depends(current_user)):
    pool = _plan_pool(user_id, timetable_id)
    return review_swap.swap(
        user_id, timetable_id, str(body.get("courseId", "")), str(body.get("replacementId", "")), pool
    )


@router.get("/plans")
def plans(ids: str, user_id: str = Depends(current_user)):
    """Stored generated plans by id, in the given order (Ask Campus links here); another user's ids are skipped."""
    from app.contracts import timetable as T

    out = []
    for raw in ids.split(",")[:5]:
        if raw.isdigit() and (found := store.get_plan(user_id, int(raw))) and found[0] != "{}":
            out.append(T.TimetablePlan.model_validate_json(found[0]).model_dump())
    if not out:
        raise ApiError(404, "NOT_FOUND", "이 후보를 찾을 수 없어요. 새로 만든 뒤 다시 열어 주세요.")
    return {"plans": out}
