"""Real TimetableService. Courses come from the real catalog when private_data/catalog.db exists
(source 'real:everytime_2026-2'), otherwise from synthetic seed courses ('synthetic'). Generated and
saved timetables persist in SQLite (CP_DB) keyed by user_id. All rules are code (CON-005)."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date

from app import services
from app.contracts import timetable as T
from app.contracts.common import FieldError, Slot
from app.errors import ApiError
from app.fakes import state
from app.features.reviews import service as reviews
from app.features.transcript import store as completed_store
from app.shared import profile_store

from . import academic_status, catalog_source, relax, review_prefs, semantic, store
from .graduation import (
    MAJOR_KEYS,
    SECOND,
    GraduationChecker,
    departments_with_rules,
    find_rule,
    needed_categories,
    preferred_codes,
    synthetic_rule,
    todo_notes,
    with_status,
)
from .llm_conditions import interpret
from .models import Course, SolverRequest
from .seed import SEED_COURSES
from .solver import Infeasible, solve
from .verifier import verify_plan

SEMESTER = "2027-1"
TRANSCRIPT_NOTE = "이수 내역을 등록하면 이미 들은 과목과 졸업요건을 반영해 더 정확해요."
COURSES = SEED_COURSES  # kept for callers/tests that import the synthetic list


def _reason(course: Course, interests: list[str], prefs: tuple[str, ...] = ()) -> str:
    if set(course.topics) & set(interests):
        base = "관심 주제와 일치해요"
    elif semantic.SEMANTIC_TOPIC in course.topics:
        base = "관심 분야와 의미가 비슷해요"
    else:
        base = "조건에 맞는 과목이에요"
    evidence = review_prefs.reason(course, prefs)
    return f"{base} · {evidence}" if evidence else base


def _profile(user_id: str) -> dict:
    """residence + department + admission year from wherever the profile really lives (SQLite in real mode)."""
    if services.mode("profile") == "real":
        profile = profile_store.get(user_id)
        if not profile:
            return {}
        return {
            "residence": profile.residence, "department": profile.department,
            "admissionYear": profile.admission_year,
        }  # fmt: skip
    return state.get(user_id).profile


def _is_freshman(profile: dict) -> bool:
    """SDD: computed, never stored. Unknown admission year counts as freshman (no transcript is demanded)."""
    year = profile.get("admissionYear")
    if profile.get("studentType") in ("freshman", "enrolled") and year is None:
        return profile["studentType"] == "freshman"
    return year is None or int(year) >= date.today().year


def _term(semester: str, admission_year: int | None) -> str | None:
    """'2027-1' for a 2026 entrant -> '2-1' (key of recommendedCourses)."""
    if admission_year is None:
        return None
    return f"{int(semester[:4]) - int(admission_year) + 1}-{semester[-1]}"


def _completed(user_id: str) -> list[dict]:
    return completed_store.list_rows(user_id) if services.mode("profile") == "real" else state.get(user_id).completed


def _save_profile_residence(user_id: str, residence: str) -> None:
    if services.mode("profile") == "real":
        profile_store.set_residence_if_missing(user_id, residence)
    else:
        state.get(user_id).profile["residence"] = residence


def student_rule(user_id: str, department: str, admission_year: int | None):
    """The department rule with the student's 복수전공/편입 status applied (None when no rule exists)."""
    rule = find_rule(department, admission_year)
    if rule is None:
        return None
    status = store.get_status(user_id)
    if not (status.get("secondMajor") or status.get("transfer")):
        return rule
    return with_status(
        rule, admission_year, second_major=status.get("secondMajor"), transfer=bool(status.get("transfer"))
    )


def _second_major_courses(pool: list[Course], second_major: str) -> list[Course]:
    """The second major's own major courses, labelled "복수전공 …" so they count toward the second-major bars."""
    other = catalog_source.load_pool(second_major) if catalog_source.available() else None
    if other is None:
        return []
    have = {c.course_id for c in pool}
    return [
        replace(c, category=SECOND + c.category)
        for c in other.courses
        if c.course_id not in have and c.category in MAJOR_KEYS
    ]


class Service:
    def _pool(self, department: str, semester: str) -> tuple[list[Course], str, list[str]]:
        """(courses, source label, visible notes)."""
        pool = catalog_source.load_pool(department) if catalog_source.available() else None
        if pool is None:
            return (
                list(SEED_COURSES),
                catalog_source.SYNTHETIC_SOURCE,
                ["카탈로그 미적재 - 데모 데이터로 만든 시간표예요. (source: synthetic)"],
            )
        if semester == "2026-2":
            basis = f"2026-2 카탈로그 기준 시간표예요. (source: {catalog_source.real_source()})"
        else:
            basis = (
                f"2026-2 과거 학기 카탈로그를 바탕으로 한 {semester} 예상 시간표예요. 실제 {semester} 개설 강의가 아니에요. "
                f"(source: {catalog_source.real_source()}; predicted-from: 2026-2)"
            )
        notes = [basis]
        if pool.irregular:
            notes.append(
                f"강의 시간이 없거나 주말에 열리는 분반 {pool.irregular}개는 자동 구성에서 제외했어요. (irregular time)"
            )
        if not reviews.available():
            notes.append("후기 통계 파일이 없어 수강 후기 요약은 표시하지 않아요. (reviews: unavailable)")
        return list(pool.courses), catalog_source.real_source(), notes

    def generate(
        self,
        user_id: str,
        req: T.TimetableRequest,
        *,
        prefer_general: bool = False,
        required_codes: frozenset[str] = frozenset(),
        use_commute: bool = True,
    ) -> T.TimetableResponse:
        """`prefer_general`, `required_codes`: internal (Ask Campus chat '교양 위주', '그 과목은 꼭'), not API fields."""
        profile = _profile(user_id)
        if not (profile.get("residence") or req.residence):
            raise ApiError(
                400, "VALIDATION_ERROR", "통학 여부를 알려 주세요.",
                fields=[FieldError(field="residence", message="통학 또는 기숙사를 선택해 주세요.")],
            )  # fmt: skip
        if req.residence:
            _save_profile_residence(user_id, req.residence)
        reading = interpret(req.request, T.ParsedConditions.model_validate(req.conditions.model_dump()))
        parsed = reading.conditions
        status = store.get_status(user_id)
        change = academic_status.parse(req.request)
        if not change.empty:
            status = academic_status.merged(status, change)
            store.put_status(user_id, status.get("secondMajor"), bool(status.get("transfer")), state.now_iso())
        courses, source, notes = self._pool(profile.get("department") or "소프트웨어학과", req.semester)
        if status.get("secondMajor") and source != catalog_source.SYNTHETIC_SOURCE:
            courses = [*courses, *_second_major_courses(courses, status["secondMajor"])]
        # LLM gave a focused interest phrase; if the LLM call itself failed, embed the raw request instead.
        query = reading.interest_query or ("" if reading.used_llm else req.request)
        close = semantic.match(courses, query) if query.strip() else {}
        interests = tuple(parsed.interests)
        if close:
            courses = [
                replace(c, topics=(*c.topics, semantic.SEMANTIC_TOPIC)) if c.course_id in close else c for c in courses
            ]
            interests = (*interests, semantic.SEMANTIC_TOPIC)
            notes = [*notes, semantic.NOTE]
        prefs = reading.review_prefs
        pref_note = review_prefs.note(prefs)
        parsed = parsed.model_copy(update={"notes": [*parsed.notes, *notes, *([pref_note] if pref_note else [])]})
        min_credits = parsed.minCredits if parsed.minCredits is not None else 9
        max_credits = parsed.maxCredits if parsed.maxCredits is not None else 18
        completed_rows = _completed(user_id)
        if not completed_rows and not _is_freshman(profile):
            # Team decision (2026-12-06): warn instead of the SDD's 409 COMPLETED_COURSES_REQUIRED, so an enrolled
            # student still gets a timetable; the UI opens the transcript panel when it sees this note.
            parsed = parsed.model_copy(update={"notes": [*parsed.notes, f"{TRANSCRIPT_NOTE} (transcript: missing)"]})
        department = profile.get("department") or "소프트웨어학과"
        if source == catalog_source.SYNTHETIC_SOURCE:
            rule = synthetic_rule()
        else:
            rule = student_rule(user_id, department, profile.get("admissionYear"))
            if rule is None:
                known = departments_with_rules()
                raise ApiError(
                    422,
                    "GRADUATION_RULE_NOT_FOUND",
                    f"{department}의 졸업요건 규칙이 아직 없어요. 지금은 2021~2026학번, 학과 {len(known)}곳"
                    f"({'·'.join(known[:3])} 등)의 규칙이 있어요.",
                )
        status_note = academic_status.note(status) if source != catalog_source.SYNTHETIC_SOURCE else None
        basis = (
            f"졸업요건 기준: {rule.label}"
            + (f" · {' · '.join(rule.status)}" if rule.status else "")
            + ("" if rule.verified else " (graduation: unverified)")
        )
        todos = todo_notes(rule, completed_rows) if source != catalog_source.SYNTHETIC_SOURCE else []
        parsed = parsed.model_copy(
            update={"notes": [*parsed.notes, basis, *([status_note] if status_note else []), *todos]}
        )
        completed_codes = {row["courseCode"] for row in completed_rows}
        preferred = preferred_codes(rule, completed_codes)
        term = _term(req.semester, profile.get("admissionYear"))
        preferred |= set(rule.recommended.get(term, ())) if term else set()
        residence = profile.get("residence") or req.residence
        solver_request = SolverRequest(
            min_credits=min_credits,
            max_credits=max_credits,
            free_days=tuple(parsed.freeDays),
            avoid_slots=tuple((s.day, s.startPeriod, s.endPeriod) for s in parsed.avoidSlots),
            keep_lunch=parsed.keepLunch,
            completed_codes=frozenset(completed_codes),
            interests=interests,
            needed_categories=needed_categories(rule, completed_rows),
            preferred_codes=frozenset(preferred - completed_codes),
            commute=residence == "commute" and use_commute,
            review_prefs=prefs if reviews.available() else (),
            prefer_general=prefer_general,
            required_codes=frozenset(required_codes),
        )
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                plans = pool.submit(solve, courses, solver_request).result(timeout=10)
        except TimeoutError as exc:
            raise ApiError(504, "TIMEOUT", "시간표를 만드는 데 시간이 너무 오래 걸려요.", retryable=True) from exc
        except Infeasible as exc:
            required = [d for d in exc.conflicts if d.startswith("required course")]
            found, hints = ([], []) if required else relax.explain(courses, solver_request)
            conflicts = [T.Conflict(conditions=names, detail=detail) for names, detail in found] or [
                T.Conflict(conditions=["conditions"], detail=d) for d in exc.conflicts
            ]
            suggestions = hints or exc.suggestions
            return T.TimetableResponse(
                status="infeasible",
                parsedConditions=parsed,
                failure=T.Failure(
                    conflicts=conflicts,
                    suggestions=[T.Suggestion(text=s.text, change=s.change) for s in suggestions],
                ),
            )
        engine = plans[0].engine if plans else "dfs"
        label = "OR-Tools CP-SAT" if engine == "cp-sat" else "규칙 탐색(DFS)"
        parsed = parsed.model_copy(update={"notes": [*parsed.notes, f"시간표 계산: {label} (solver: {engine})"]})
        checker = GraduationChecker(rule)
        valid = [p for p in plans if verify_plan(p.courses, min_credits, max_credits).valid]
        if not valid:
            return T.TimetableResponse(
                status="infeasible",
                parsedConditions=parsed,
                failure=T.Failure(
                    conflicts=[T.Conflict(conditions=["verifier"], detail="검증을 통과한 계획이 없어요.")],
                    suggestions=[],
                ),
            )
        ids = store.replace_plans(user_id, req.semester, valid, state.now_iso())
        responses = []
        for timetable_id, plan in zip(ids, valid, strict=True):
            tcourses = [
                T.TimetableCourse(
                    courseId=c.course_id, courseCode=c.code, section=c.section, courseName=c.name,
                    credits=c.credits, category=c.category,
                    schedule=[Slot(day=d, startPeriod=s, endPeriod=e) for d, s, e in c.schedule],
                    classroom=c.classroom,
                    reviewSummary=reviews.summarize(c.lecture_id),
                    reason=_reason(c, parsed.interests, solver_request.review_prefs),
                )
                for c in plan.courses
            ]  # fmt: skip
            response = T.TimetablePlan(
                timetableId=timetable_id,
                totalCredits=plan.total_credits,
                reason=" · ".join(
                    x
                    for x in (
                        f"{plan.total_credits:g}학점 · 조건을 반영한 구성",
                        review_prefs.plan_rating(plan.courses),
                    )
                    if x
                ),
                courses=tcourses,
                graduationStatus=checker.check(completed_rows, plan.courses),
            )
            store.put_plan(user_id, timetable_id, response.model_dump_json())
            responses.append(response)
        return T.TimetableResponse(status="ok", parsedConditions=parsed, plans=responses)

    def _changed_courses(self, user_id: str, semester: str, plan: T.TimetablePlan) -> list[FieldError]:
        """SDD 6장: re-check a generated plan against the catalog right before saving (closed / moved / credits)."""
        courses, _source, _notes = self._pool(_profile(user_id).get("department") or "소프트웨어학과", semester)
        # sections of other departments (a plan built in Ask Campus) are checked against the same catalog
        from . import cross_major

        courses = cross_major.with_sections_of(courses, [c.courseId for c in plan.courses])
        current = {c.course_id: c for c in courses}
        changed: list[FieldError] = []
        for c in plan.courses:
            label = f"{c.courseCode}-{c.section} {c.courseName}"
            now = current.get(c.courseId)
            if now is None:
                changed.append(FieldError(field=c.courseId, message=f"{label}: 폐강됐거나 목록에서 빠졌어요."))
            elif {(s.day, s.startPeriod, s.endPeriod) for s in c.schedule} != set(now.schedule):
                changed.append(FieldError(field=c.courseId, message=f"{label}: 수업 시간이 바뀌었어요."))
            elif now.credits != c.credits:
                changed.append(FieldError(field=c.courseId, message=f"{label}: 학점이 바뀌었어요."))
        return changed

    def save(self, user_id: str, timetable_id: int, req: T.SaveRequest) -> T.SaveResponse:
        found = store.get_plan(user_id, timetable_id)
        if found is None:
            raise ApiError(404, "NOT_FOUND", "시간표를 찾을 수 없어요.")
        plan = T.TimetablePlan.model_validate_json(found[0])
        changed = self._changed_courses(user_id, found[1], plan)
        if changed:
            raise ApiError(
                409, "COURSE_CHANGED", "만든 뒤에 바뀐 과목이 있어요. 같은 조건으로 다시 만들어 주세요.", fields=changed
            )
        if req.mode is None and store.has_saved(user_id):
            raise ApiError(409, "SAVED_TIMETABLE_EXISTS", "이미 저장한 시간표가 있어요. 덮어쓸까요, 추가할까요?")
        timestamp = state.now_iso()
        store.save(
            user_id,
            {
                "timetableId": timetable_id,
                "semester": found[1],
                "totalCredits": plan.totalCredits,
                "courseCodes": [f"{c.courseCode}-{c.section}" for c in plan.courses],
                "createdAt": timestamp,
            },
            overwrite=req.mode == "overwrite",
        )
        return T.SaveResponse(timetableId=timetable_id, isSaved=True, savedAt=timestamp)

    def saved(self, user_id: str) -> T.SavedTimetables:
        return T.SavedTimetables(timetables=[T.SavedTimetable.model_validate(r) for r in store.saved_rows(user_id)])
