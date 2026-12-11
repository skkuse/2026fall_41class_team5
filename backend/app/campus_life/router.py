from fastapi import APIRouter, Depends, File, Response, UploadFile

from app.deps import current_user

from .service import CampusLifeService

router = APIRouter(prefix="/events", tags=["campus-life-beta"])
service = CampusLifeService()


@router.get("/today")
def today(user_id: str = Depends(current_user)):
    return {"events": service.today(user_id), "timezone": "Asia/Seoul", "provenance": "synthetic"}


@router.post("/personal", status_code=201)
def create_personal(body: dict, user_id: str = Depends(current_user)):
    return service.create(user_id, body)


@router.put("/personal/{event_id}")
def edit_personal(event_id: str, body: dict, user_id: str = Depends(current_user)):
    return service.update(user_id, event_id, body)


@router.delete("/personal/{event_id}", status_code=204)
def delete_personal(event_id: str, user_id: str = Depends(current_user)):
    service.delete(user_id, event_id)
    return Response(status_code=204)


@router.post("/import/ics")
async def import_ics(file: UploadFile = File(...), user_id: str = Depends(current_user)):
    name = (file.filename or "").lower()
    if not name.endswith(".ics") or file.content_type not in {
        "text/calendar",
        "application/ics",
        "application/octet-stream",
        None,
    }:
        from app.errors import ApiError

        raise ApiError(415, "ICS_TYPE", "확장자가 .ics인 iCalendar 파일만 가져올 수 있어요.")
    raw = await file.read(1_000_001)
    count, removed = service.import_ics(user_id, raw)
    return {
        "imported": count,
        "removed": removed,
        "recurring": service.recurring(raw),
        "source": "user-imported ICS",
        "provenance": "user_imported",
    }


@router.put("/import/ics/{event_id}/type")
def set_imported_type(event_id: str, body: dict, user_id: str = Depends(current_user)):
    return service.set_imported_type(user_id, event_id, body.get("eventType"))


@router.delete("/import/ics", status_code=200)
def delete_imported_ics(user_id: str = Depends(current_user)):
    return {"deleted": service.delete_imported(user_id), "source": "user-imported ICS"}
