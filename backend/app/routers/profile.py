"""Onboarding / profile / completed courses. Routes: SDD 6.7 table, 6.9. Logic lives in the service."""

from fastapi import APIRouter, Depends, File, UploadFile

from app import services
from app.contracts import profile as P
from app.deps import current_user
from app.errors import ApiError

router = APIRouter(tags=["profile"])
svc = lambda: services.get("profile")  # noqa: E731
MAX_PDF = 10 * 1024 * 1024


@router.get("/users/me", response_model=P.UserMe)
def me(user_id: str = Depends(current_user)):
    return svc().me(user_id)


@router.get("/departments", response_model=P.Departments)
def departments(user_id: str = Depends(current_user)):
    return svc().departments(user_id)


@router.get("/onboarding/draft", response_model=P.OnboardingDraft)
def get_draft(user_id: str = Depends(current_user)):
    return svc().get_draft(user_id)


@router.put("/onboarding/draft", response_model=P.OnboardingDraftSaved)
def put_draft(body: P.OnboardingDraft, user_id: str = Depends(current_user)):
    return svc().put_draft(user_id, body)


@router.post("/onboarding/complete", response_model=P.OnboardingCompleteResponse)
def complete(body: P.OnboardingCompleteRequest, user_id: str = Depends(current_user)):
    return svc().complete_onboarding(user_id, body)


@router.get("/profile", response_model=P.Profile)
def get_profile(user_id: str = Depends(current_user)):
    return svc().get_profile(user_id)


@router.put("/profile", response_model=P.ProfileUpdated)
def update_profile(body: P.ProfileUpdate, user_id: str = Depends(current_user)):
    return svc().update_profile(user_id, body)


@router.get("/courses/search", response_model=P.CourseSearchResponse)
def search_courses(q: str, user_id: str = Depends(current_user)):
    return svc().search_courses(user_id, q)


@router.post("/completed-courses/extract/text", response_model=P.ExtractResponse)
def extract_text(body: P.ExtractTextRequest, user_id: str = Depends(current_user)):
    return svc().extract_text(user_id, body.text)


@router.post("/completed-courses/extract/pdf", response_model=P.ExtractResponse)
async def extract_pdf(file: UploadFile = File(...), user_id: str = Depends(current_user)):
    data = await file.read(MAX_PDF + 1)
    if len(data) > MAX_PDF:
        raise ApiError(413, "FILE_TOO_LARGE", "10MB 이하의 PDF만 올릴 수 있어요.")
    return svc().extract_pdf(user_id, data)


@router.get("/completed-courses", response_model=P.CompletedCourseList)
def list_completed(user_id: str = Depends(current_user)):
    return svc().list_completed(user_id)


@router.put("/completed-courses", response_model=P.CompletedCourseSaved)
def save_completed(body: P.CompletedCourseSaveRequest, user_id: str = Depends(current_user)):
    return svc().save_completed(user_id, body)
