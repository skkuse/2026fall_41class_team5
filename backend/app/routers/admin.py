"""DG-2 MOCK admin. Routes: SDD 6.7 (관리자 rows), 6.15. Every route requires role=admin (403 FORBIDDEN). OWNER: P6."""

from fastapi import APIRouter, Depends, Response

from app import services
from app.contracts import admin as M
from app.deps import current_admin

router = APIRouter(prefix="/admin", tags=["admin (MOCK)"])
svc = lambda: services.get("admin")  # noqa: E731


@router.get("/crawl-targets", response_model=M.CrawlTargetList)
def crawl_targets(admin: str = Depends(current_admin)):
    return svc().crawl_targets(admin)


@router.post("/crawl-targets", response_model=M.CrawlTargetCreated, status_code=201)
def add_crawl_target(body: M.CrawlTargetCreate, admin: str = Depends(current_admin)):
    return svc().add_crawl_target(admin, body)


@router.delete("/crawl-targets/{target_id}", status_code=204)
def delete_crawl_target(target_id: int, admin: str = Depends(current_admin)):
    svc().delete_crawl_target(admin, target_id)


@router.post("/crawl-runs", response_model=M.CrawlRunResponse, status_code=202)
def run_crawl(body: M.CrawlRunRequest, admin: str = Depends(current_admin)):
    return svc().run_crawl(admin, body)


@router.get("/review-cases", response_model=M.ReviewCaseList)
def review_cases(status: str | None = None, admin: str = Depends(current_admin)):
    return svc().review_cases(admin, status)


@router.put("/review-cases/{case_id}", response_model=M.ReviewResultResponse)
def save_review(case_id: int, body: M.ReviewResultRequest, admin: str = Depends(current_admin)):
    return svc().save_review(admin, case_id, body)


@router.get("/activities", response_model=M.AdminActivityList)
def activities(admin: str = Depends(current_admin)):
    return svc().activities(admin)


@router.post("/activities", response_model=M.AdminActivityCreated, status_code=201)
def create_activity(body: M.AdminActivityCreate, admin: str = Depends(current_admin)):
    return svc().create_activity(admin, body)


@router.put("/activities/{activity_id}", response_model=M.AdminActivityUpdated)
def update_activity(activity_id: int, body: M.AdminActivityUpdate, admin: str = Depends(current_admin)):
    return svc().update_activity(admin, activity_id, body)


@router.delete("/activities/{activity_id}", status_code=204)
def delete_activity(activity_id: int, admin: str = Depends(current_admin)):
    svc().delete_activity(admin, activity_id)


@router.get("/graduation-rules", response_model=M.GraduationRule)
def graduation_rule(department: str, admissionYear: int, admin: str = Depends(current_admin)):
    return svc().graduation_rule(admin, department, admissionYear)


@router.put("/graduation-rules", response_model=M.GraduationRuleSaved)
def save_graduation_rule(body: M.GraduationRuleSave, response: Response, admin: str = Depends(current_admin)):
    saved, created = svc().save_graduation_rule(admin, body)
    response.status_code = 201 if created else 200
    return saved
