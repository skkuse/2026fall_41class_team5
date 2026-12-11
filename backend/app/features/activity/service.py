"""Real ActivityService: SQLite (CP_DB) + rule-based ranking + preference memory."""

from datetime import date

from app.contracts import activity as A
from app.errors import ApiError
from app.features.memory import db
from app.shared import preference_store, profile_store

from . import catalog, ranking

CATEGORIES = ("all", "club", "extracurricular", "student_council", "external")


def _now() -> str:
    from app.fakes import state  # shared KST clock helper only

    return state.now_iso()


class Service:
    def _divisions(self, user_id: str) -> list[str]:
        rows = db.conn().execute("SELECT division FROM club_divisions WHERE user_id=? ORDER BY division", (user_id,))
        return [r["division"] for r in rows]

    def _feedback(self, user_id: str) -> dict[int, set[str]]:
        out: dict[int, set[str]] = {}
        for r in db.conn().execute("SELECT activity_id, type FROM feedback WHERE user_id=?", (user_id,)):
            out.setdefault(r["activity_id"], set()).add(r["type"])
        return out

    def _context(self, user_id: str, today: date) -> ranking.UserContext:
        return ranking.UserContext(
            divisions=set(self._divisions(user_id)),
            campus=profile_store.campus(user_id),
            weights=preference_store.weights(user_id, today),
            feedback=self._feedback(user_id),
        )

    def recommendations(self, user_id, category, division):
        if category not in CATEGORIES:
            raise ApiError(400, "VALIDATION_ERROR", "알 수 없는 분류예요.")
        today = date.today()
        with db.LOCK:
            ctx = self._context(user_id, today)
        needs = not ctx.divisions
        cands = [a for a in catalog.candidates(today, category) if not (needs and a.category == "club")]
        cards = [
            A.ActivityCard(
                activityId=a.id, name=a.name, category=a.category, division=a.division, campus=a.campus,
                reason=ranking.reason(a, ctx, today), recruitStart=a.recruit_start, recruitEnd=a.recruit_end,
                isSaved="save" in ctx.feedback.get(a.id, set()), needsCheck=a.needs_check,
            )
            for a in ranking.rank(cands, ctx, today, division)
        ]  # fmt: skip
        return A.ActivityRecommendations(activities=cards, needsClubDivisions=needs, generatedAt=_now())

    def feedback(self, user_id, activity_id, req):
        row = catalog.raw(activity_id)
        if row is None:
            raise ApiError(404, "NOT_FOUND", "활동을 찾을 수 없어요.")
        today = date.today()
        with db.LOCK:
            c = db.conn()
            try:
                candidate = self._candidate_for_user(user_id, row, today)
                c.execute(
                    "INSERT OR IGNORE INTO feedback(user_id,activity_id,type,at) VALUES(?,?,?,?)",
                    (user_id, activity_id, req.type, today.isoformat()),
                )
                changed = preference_store.record_event(
                    user_id,
                    activity_id,
                    req.type,
                    candidate.division,
                    candidate.tags,
                    today,
                    commit=False,
                )
                c.commit()
            except Exception:
                c.rollback()
                raise
        return A.FeedbackResponse(
            activityId=activity_id,
            type=req.type,
            # Untagged departments still record feedback and its idempotency event.
            preferenceUpdated=changed and (candidate.recruitment_status != "not_applicable" or bool(candidate.tags)),
            alertRegistered=(
                req.type == "save"
                and candidate.recruit_end is not None
                and candidate.recruitment_status != "unknown"
                and candidate.recruit_end >= today.isoformat()
            ),
        )

    def save_divisions(self, user_id, req):
        divisions = list(dict.fromkeys(req.divisions))
        with db.LOCK:
            c = db.conn()
            try:
                # Serialize replacements even when this user has no division rows yet.
                c.execute(
                    "INSERT INTO users(user_id) VALUES(?) ON CONFLICT(user_id) DO UPDATE SET user_id=excluded.user_id",
                    (user_id,),
                )
                c.execute("DELETE FROM club_divisions WHERE user_id=?", (user_id,))
                c.executemany(
                    "INSERT INTO club_divisions(user_id,division) VALUES(?,?)", [(user_id, d) for d in divisions]
                )
                preference_store.sync_divisions(user_id, divisions, commit=False)
                c.commit()
            except Exception:
                c.rollback()
                raise
        return A.ClubDivisionsResponse(divisions=divisions, preferenceInitialized=True)

    def _candidate_for_user(self, user_id: str, row: dict, today: date) -> ranking.Candidate:
        a = catalog.candidate(row, today)
        return ranking.best_affiliation(a, self._context(user_id, today), today) if a.affiliations else a

    def reset_preferences(self, user_id: str) -> None:
        """Forget learned preferences and return to the profile-seeded state (service-level; no endpoint yet, see
        docs/worklogs/p4/contract-request.md). Forgets weights, the event ledger and not_interested marks;
        participate/save history stays. Onboarding answers and chosen divisions are seeded again."""
        with db.LOCK:
            c = db.conn()
            preference_store.reset(user_id)
            c.execute("DELETE FROM feedback WHERE user_id=? AND type='not_interested'", (user_id,))
            profile = profile_store.get(user_id)
            c.commit()
            if profile is not None:
                preference_store.sync_onboarding(
                    user_id, list(profile.interests), list(profile.hobbies), list(profile.goals)
                )
            preference_store.sync_divisions(user_id, self._divisions(user_id))

    def detail(self, user_id, activity_id):
        row = catalog.raw(activity_id)
        if row is None:
            raise ApiError(404, "NOT_FOUND", "활동을 찾을 수 없어요.")
        today = date.today()
        with db.LOCK:
            a = self._candidate_for_user(user_id, row, today)
            preference_store.record_event(user_id, activity_id, "open", a.division, a.tags, today)
            last = db.conn().execute(
                "SELECT type FROM feedback WHERE user_id=? AND activity_id=? ORDER BY seq DESC LIMIT 1",
                (user_id, activity_id),
            ).fetchone()  # fmt: skip
        return A.ActivityDetail(
            activityId=a.id, name=a.name, category=a.category, division=a.division, campus=a.campus,
            description=row["description"], meetingInfo=row["meeting"], recruitStart=a.recruit_start,
            recruitEnd=a.recruit_end, applyUrl=row["apply_url"], myFeedback=last["type"] if last else None,
        )  # fmt: skip

    def history(self, user_id):
        today = date.today()
        with db.LOCK:
            rows = db.conn().execute(
                "SELECT activity_id, type, at FROM feedback WHERE user_id=? AND type IN ('participate','save') ORDER BY seq",
                (user_id,),
            ).fetchall()  # fmt: skip
        by_id = {
            aid: candidate
            for aid in {r["activity_id"] for r in rows}
            if (candidate := catalog.historical_candidate(aid, today)) is not None
        }
        return A.ActivityHistory(
            participated=[
                A.ParticipatedItem(activityId=r["activity_id"], name=by_id[r["activity_id"]].name, at=r["at"])
                for r in rows if r["type"] == "participate" and r["activity_id"] in by_id
            ],
            saved=[
                A.SavedItem(
                    activityId=r["activity_id"], name=by_id[r["activity_id"]].name,
                    recruitEnd=by_id[r["activity_id"]].recruit_end,
                )
                for r in rows if r["type"] == "save" and r["activity_id"] in by_id
            ],
        )  # fmt: skip
