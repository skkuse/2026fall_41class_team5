"""Real ProfileService: SQLite (CP_DB). The 5 transcript/course methods delegate to
app.features.transcript.service.Service (P5) when it exists, otherwise to the Fake."""

import importlib
import json

from app.contracts import profile as P
from app.errors import ApiError
from app.features.memory import db
from app.features.profile.departments import department_campus, department_names, validate_department
from app.features.profile.validation import OPTION_FIELDS, check_options, profile_changes, student_type
from app.shared import preference_store


def _now() -> str:
    from app.fakes import state

    return state.now_iso()


def campus_of(user_id: str) -> str | None:
    row = db.conn().execute("SELECT department FROM users WHERE user_id=?", (user_id,)).fetchone()
    return department_campus(row["department"]) if row else None


def _transcript():
    try:
        return importlib.import_module("app.features.transcript.service").Service()
    except ModuleNotFoundError:
        from app.fakes.profile import FakeProfileService

        return FakeProfileService()


class Service:
    def __init__(self) -> None:
        self._tx = None

    @property
    def tx(self):
        if self._tx is None:
            self._tx = _transcript()
        return self._tx

    def _row(self, user_id: str):
        with db.LOCK:
            c = db.conn()
            c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)", (user_id,))
            c.commit()
            return c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

    def me(self, user_id):
        return P.UserMe(userId=user_id, onboardingDone=bool(self._row(user_id)["onboarding_done"]))

    def departments(self, user_id):
        return P.Departments(departments=department_names())

    def get_draft(self, user_id):
        raw = self._row(user_id)["draft"]
        return (
            P.OnboardingDraft.model_validate_json(raw)
            if raw
            else P.OnboardingDraft(step=1, answers=P.OnboardingAnswers())
        )

    def put_draft(self, user_id, draft):
        validate_department(draft.answers.department)
        self._row(user_id)
        with db.LOCK:
            db.conn().execute("UPDATE users SET draft=? WHERE user_id=?", (draft.model_dump_json(), user_id))
            db.conn().commit()
        return P.OnboardingDraftSaved(savedStep=draft.step)

    def complete_onboarding(self, user_id, req):
        if self._row(user_id)["onboarding_done"]:
            raise ApiError(409, "ONBOARDING_ALREADY_DONE", "이미 온보딩을 마쳤어요.")
        check_options(req.model_dump())
        year = req.admissionYear
        status = student_type(year)
        minutes = req.commuteMinutes if req.residence == "commute" else None
        has_courses = bool(self.tx.list_completed(user_id).courses) if status == "enrolled" else False
        with db.LOCK:
            c = db.conn()
            try:
                updated = c.execute(
                    "UPDATE users SET onboarding_done=1, draft=NULL, department=?, admission_year=?, student_type=?, "
                    "age=?, gender=?, residence=?, commute_minutes=?, hobbies=?, interests=?, goals=?, goal_text=?, "
                    "updated_at=? WHERE user_id=? AND onboarding_done=0",
                    (
                        req.department, year, status, req.age, req.gender, req.residence, minutes,
                        json.dumps(req.hobbies), json.dumps(req.interests), json.dumps(req.goals),
                        (req.goalText or "").strip() or None, _now(), user_id,
                    ),
                )  # fmt: skip
                if updated.rowcount == 0:
                    raise ApiError(409, "ONBOARDING_ALREADY_DONE", "이미 온보딩을 마쳤어요.")
                preference_store.init_onboarding(user_id, req.interests, req.hobbies, req.goals, commit=False)
                c.commit()
            except Exception:
                c.rollback()
                raise
        return P.OnboardingCompleteResponse(
            onboardingDone=True, admissionYear=year, studentType=status,
            hasCompletedCourses=has_courses, firstPickStatus="ready",
        )  # fmt: skip

    def get_profile(self, user_id):
        r = self._row(user_id)
        if not r["onboarding_done"]:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")
        with db.LOCK:
            divs = [x["division"] for x in db.conn().execute(
                "SELECT division FROM club_divisions WHERE user_id=? ORDER BY division", (user_id,))]  # fmt: skip
        return P.Profile(
            department=r["department"], admissionYear=r["admission_year"], studentType=r["student_type"],
            age=r["age"], gender=r["gender"], residence=r["residence"], commuteMinutes=r["commute_minutes"],
            hobbies=json.loads(r["hobbies"]), interests=json.loads(r["interests"]), goals=json.loads(r["goals"]),
            goalText=r["goal_text"], clubDivisions=divs, notifyOffsets=json.loads(r["notify_offsets"]),
            updatedAt=r["updated_at"],
        )  # fmt: skip

    def update_profile(self, user_id, req):
        r = self._row(user_id)
        if not r["onboarding_done"]:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")
        sent = profile_changes(req)
        changes: dict = {}
        for key, col in (
            ("department", "department"), ("admissionYear", "admission_year"), ("studentType", "student_type"),
            ("age", "age"), ("gender", "gender"), ("residence", "residence"),
            ("commuteMinutes", "commute_minutes"), ("goalText", "goal_text"),
        ):  # fmt: skip
            if key in sent:
                changes[col] = sent[key]
        for key in OPTION_FIELDS:
            if key in sent:
                changes[key] = json.dumps(sent[key])
        if "notifyOffsets" in sent:
            changes["notify_offsets"] = json.dumps(sent["notifyOffsets"])
        now = _now()
        with db.LOCK:
            c = db.conn()
            try:
                sets = ", ".join(f"{k}=?" for k in [*changes, "updated_at"])
                c.execute(f"UPDATE users SET {sets} WHERE user_id=?", [*changes.values(), now, user_id])  # noqa: S608
                if {"residence", "commuteMinutes"} & sent.keys():
                    c.execute(
                        "UPDATE users SET commute_minutes=NULL WHERE user_id=? AND residence='dorm'",
                        (user_id,),
                    )
                if any(k in sent for k in OPTION_FIELDS):
                    cur = c.execute(
                        "SELECT interests, hobbies, goals FROM users WHERE user_id=?", (user_id,)
                    ).fetchone()
                    preference_store.sync_onboarding(
                        user_id,
                        json.loads(cur["interests"]),
                        json.loads(cur["hobbies"]),
                        json.loads(cur["goals"]),
                        commit=False,
                    )
                c.commit()
            except Exception:
                c.rollback()
                raise
        return P.ProfileUpdated(updatedAt=now)

    # --- P5-owned transcript/course methods: delegate -------------------------------------------
    def search_courses(self, user_id, q):
        return self.tx.search_courses(user_id, q)

    def extract_text(self, user_id, text):
        return self.tx.extract_text(user_id, text)

    def extract_pdf(self, user_id, data):
        return self.tx.extract_pdf(user_id, data)

    def list_completed(self, user_id):
        return self.tx.list_completed(user_id)

    def save_completed(self, user_id, req):
        return self.tx.save_completed(user_id, req)
