"""Timetable (F5). Routes: SDD 6.13. CP-SAT must not block the event loop (run in a worker)."""

import os
from importlib import import_module

from fastapi import APIRouter, Depends, Query

from app import services
from app.contracts import timetable as T
from app.deps import current_user
from app.errors import ApiError

router = APIRouter(prefix="/timetables", tags=["timetable"])
svc = lambda: services.get("timetable")  # noqa: E731


def beta_svc():
    if os.getenv("CP_BETA") != "1":
        raise ApiError(404, "NOT_FOUND", "베타 시간표 기능을 찾을 수 없어요.")
    return import_module("app.features.timetable.beta").BetaTimetableService()


@router.post("/generate", response_model=T.TimetableResponse)
def generate(body: T.TimetableRequest, user_id: str = Depends(current_user)):
    return svc().generate(user_id, body)


@router.get("/saved", response_model=T.SavedTimetables)
def saved(user_id: str = Depends(current_user)):
    return svc().saved(user_id)


@router.post("/{timetable_id}/save", response_model=T.SaveResponse)
def save(timetable_id: int, body: T.SaveRequest | None = None, user_id: str = Depends(current_user)):
    return svc().save(user_id, timetable_id, body or T.SaveRequest())


@router.get("/beta/courses", include_in_schema=False)
def beta_courses(
    q: str = "", page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), _: str = Depends(current_user)
):
    return beta_svc().search(q, page, limit)


@router.get("/beta/courses/by-id", include_in_schema=False)
def beta_courses_by_id(ids: str = "", _user: str = Depends(current_user)):
    return beta_svc().by_ids([x for x in ids.split(",") if x][:40])


@router.get("/beta/draft", include_in_schema=False)
def beta_draft(user_id: str = Depends(current_user)):
    return beta_svc().draft(user_id)


@router.post("/beta/draft/{course_id}", include_in_schema=False)
def beta_add(course_id: str, user_id: str = Depends(current_user)):
    result = beta_svc().add(user_id, course_id)
    if "error" in result:
        code = result["error"]
        status = 409 if code == "TIME_CONFLICT" else 400
        raise ApiError(
            status,
            code,
            {
                "TIME_CONFLICT": "시간이 겹쳐요.",
                "IRREGULAR_TIME": "비정규 시간 강의는 추가할 수 없어요.",
                "NOT_FOUND": "강의를 찾을 수 없어요.",
            }[code],
        )
    return result


@router.delete("/beta/draft/{course_id}", include_in_schema=False)
def beta_remove(course_id: str, user_id: str = Depends(current_user)):
    return beta_svc().remove(user_id, course_id)
