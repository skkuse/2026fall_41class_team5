"""Real transcript/course service (FR-COM-08/09, NFR-PER-10).

Course search and `needsCheck` use the real catalog when private_data/catalog.db exists, otherwise the
synthetic seed courses. Text/PDF are parsed in memory and never stored; only the user-confirmed
completed courses are saved (SQLite, per user_id). All checks are code, no LLM.
"""

import sqlite3

from app.contracts import profile as P
from app.contracts.common import FieldError
from app.errors import ApiError
from app.features.timetable import catalog_source
from app.features.timetable.seed import SEED_COURSES

from . import gls, parser, store

MAX_PDF_BYTES = 5 * 1024 * 1024


def _now() -> str:
    from app.fakes import state

    return state.now_iso()


def _area(category: str) -> str:
    return "교양" if category.startswith("교양") else "전공" if category.startswith("전공") else "기타"


class Service:
    # --- search -------------------------------------------------------------------------------
    def search_courses(self, user_id: str, q: str) -> P.CourseSearchResponse:
        q = q.strip()
        if not q:
            return P.CourseSearchResponse(courses=[])
        path = catalog_source.catalog_path()
        if path is None:
            low = q.lower()
            return P.CourseSearchResponse(
                courses=[
                    P.CourseSearchItem(
                        courseCode=c.code,
                        courseName=c.name,
                        credits=c.credits,
                        category=c.category,
                        area=_area(c.category),
                    )
                    for c in SEED_COURSES
                    if low in c.name.lower() or low in c.code.lower()
                ]
            )
        like = f"%{q.lower()}%"
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute(
                "SELECT course_code, MIN(name) AS name, MAX(credit) AS credit FROM sections "
                "WHERE LOWER(name) LIKE ? OR LOWER(course_code) LIKE ? GROUP BY course_code ORDER BY course_code LIMIT 30",
                (like, like),
            ).fetchall()
        return P.CourseSearchResponse(
            courses=[
                P.CourseSearchItem(
                    courseCode=r["course_code"], courseName=r["name"], credits=r["credit"] or 0,
                    category="교양" if r["course_code"].startswith("GE") else "전공", area="교양" if r["course_code"].startswith("GE") else "전공",
                )
                for r in rows
            ]
        )  # fmt: skip

    # --- extraction ---------------------------------------------------------------------------
    def _known(self) -> set[str]:
        return catalog_source.known_codes() or {c.code for c in SEED_COURSES}

    def _response(
        self, rows: list[parser.TranscriptRow], in_progress: int, credits_match: bool | None = None
    ) -> P.ExtractResponse:
        out = [
            P.ExtractRow(
                courseName=r.course_name, courseCode=r.course_code, credits=r.credits, category=r.category,
                area=r.area or _area(r.category), semester=r.semester, needsCheck=r.needs_check,
            )
            for r in rows
        ]  # fmt: skip
        return P.ExtractResponse(
            rows=out,
            needsCheckCount=sum(r.needsCheck for r in out),
            inProgressCount=in_progress,
            creditsMatch=credits_match,
        )

    def _gls(self, result: gls.GlsResult) -> P.ExtractResponse:
        return self._response(result.rows, result.in_progress, result.credits_match)

    def extract_text(self, user_id: str, text: str) -> P.ExtractResponse:
        if gls.is_gls(text):
            return self._gls(gls.parse_text(text, self._known()))
        rows, in_progress = parser.parse_with_progress(text, self._known())
        return self._response(rows, in_progress)

    def extract_pdf(self, user_id: str, data: bytes) -> P.ExtractResponse:
        if not data.startswith(b"%PDF"):
            raise ApiError(415, "UNSUPPORTED_FILE_TYPE", "PDF 파일만 올릴 수 있어요.")
        if len(data) > MAX_PDF_BYTES:
            raise ApiError(413, "FILE_TOO_LARGE", "파일이 너무 커요. 5MB 이하 PDF를 올려 주세요.")
        result = gls.parse_pdf(data, self._known())  # in memory only; nothing is written to disk
        if result is not None:
            if not result.rows and not result.in_progress:
                raise ApiError(
                    422, "NO_COURSES_FOUND", "과목을 찾지 못했어요. 텍스트로 붙여넣거나 검색해서 추가해 주세요."
                )
            return self._gls(result)
        text = parser.pdf_text(data)
        if not text.strip():
            raise ApiError(422, "PDF_NO_TEXT", "텍스트를 읽을 수 없는 PDF예요. 텍스트로 붙여넣어 주세요.")
        rows, in_progress = parser.parse_with_progress(text, self._known())
        return self._response(rows, in_progress)

    # --- completed courses (persistent, per user) ---------------------------------------------
    def list_completed(self, user_id: str) -> P.CompletedCourseList:
        return P.CompletedCourseList(courses=[P.CompletedCourse.model_validate(r) for r in store.list_rows(user_id)])

    def save_completed(self, user_id: str, req: P.CompletedCourseSaveRequest) -> P.CompletedCourseSaved:
        seen: set[tuple[str, str]] = set()
        for i, c in enumerate(req.courses):
            key = (c.courseCode, c.semester)
            if key in seen:
                raise ApiError(
                    409, "DUPLICATE_COURSE", "같은 학기에 같은 과목이 있어요.",
                    fields=[FieldError(field=f"courses[{i}]", message="중복 과목")],
                )  # fmt: skip
            seen.add(key)
        store.replace_rows(user_id, [c.model_dump() for c in req.courses])
        return P.CompletedCourseSaved(savedCount=len(req.courses), updatedAt=_now())
