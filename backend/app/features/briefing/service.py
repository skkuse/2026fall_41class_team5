"""Real SQLite-backed BriefingService.

Live mode (default) ranks on every request. Daily mode (`CP_BRIEFING_DAILY=1`, see `schedule.py`) shows the list saved
by the early-morning job: new notices wait for the next list, while pins, closed deadlines and D-days apply at once.
"""

from datetime import date, timedelta

from app.contracts import briefing as B
from app.contracts import chat as C
from app.errors import ApiError
from app.fakes import state as clock  # time helpers only (KST today, CP_FAKE_TODAY): same clock as the guide

from . import learning, schedule
from .repo import BriefingRepository
from .scoring import ScoredCandidate, rank_candidates

LIMIT = 10  # cards per list (FR-F3-01)


class Service:
    def __init__(self, repo: BriefingRepository | None = None):
        self.repo = repo or BriefingRepository()

    def _guard(self, user_id: str):
        if not self.repo.onboarding_done(user_id):
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")

    @staticmethod
    def _date(value):
        return date.fromisoformat(value) if value else None

    @staticmethod
    def _reason(reason: str, row) -> str:
        """Source label + dates ride in `reason` after ' | ' (no contract field yet; see p2/contract-request.md)."""
        parts = [reason or "학교생활 가이드", row["label"]]
        for key, word in (("posted_at", "게시"), ("collected_at", "수집"), ("updated_at", "갱신")):
            if row.get(key):
                parts.append(f"{word} {str(row[key])[:10]}")
        return " | ".join(parts)

    def _candidates(self, rows) -> list[dict]:
        return [
            {
                "briefing_id": row["briefing_id"],
                "title": row["title"],
                "deadline": self._date(row["deadline"]),
                "deadline_certain": bool(row["deadline_certain"]),
                "target_score": row["target_score"],
                "interest_score": row["interest_score"],
                "trend_score": row["trend_score"],
                "trend_label": row.get("trend_label"),
                "target_label": row.get("target_label"),
                "interest_label": row.get("interest_label"),
                "viewed": row["viewed"],
                "pinned": row["pinned"],
            }
            for row in rows
        ]

    def _card(self, row, scored: ScoredCandidate, today: date) -> B.BriefingCard:
        deadline = self._date(row["deadline"])
        certain = bool(deadline and row["deadline_certain"])
        return B.BriefingCard(
            briefingId=row["briefing_id"],
            title=row["title"],
            summary=row["summary"],
            sourceUrl=row["source_url"],
            reason=self._reason(scored.reason, row),
            isPinned=bool(row["pinned"]),
            guideCardId=row["guide_card_id"],
            deadline=deadline.isoformat() if deadline else None,
            dday=(deadline - today).days if certain else None,  # contract: null if no/uncertain deadline
            deadlineCertain=certain,
        )

    def _ranked(self, rows, today: date) -> list[ScoredCandidate]:
        """Every open notice: pinned first, then by score (FR-F3-02..05)."""
        return rank_candidates(self._candidates(rows), today, limit=len(rows))

    def _saved_ids(self, ranked: list[ScoredCandidate]) -> list[int]:
        # chat pins are the user's own questions: they ride only on the pinned-first rule, never in a saved list
        return [c.briefing_id for c in ranked if self.repo.stable_id(c.briefing_id)][:LIMIT]

    def _daily(self, user_id: str, rows, ranked: list[ScoredCandidate]):
        """(cards in order, brief date, stale) from the saved list; a missing list is made now (FR-F3-01, UC-06 E1).

        Today's list is shown as saved; yesterday's is shown marked stale when today's run has not happened; an older
        list, or one made for another department/interests, is replaced by a list ranked now. Pinned cards come first
        and closed deadlines drop out at once, as in live mode.
        """
        day = schedule.brief_date()
        key = self.repo.profile_key(user_id)
        saved = self.repo.saved_list(user_id, day)
        self.repo.mark_seen(user_id, clock.today())
        if saved is None or saved.profile_key != key or saved.brief_date < day - timedelta(days=1):
            ids = self._saved_ids(ranked)
            self.repo.save_list(user_id, day, key, ids, schedule.settings()["keep_days"])
            brief_date = day
        else:
            ids, brief_date = list(saved.briefing_ids), saved.brief_date
        pinned = {row["briefing_id"] for row in rows if row["pinned"]}
        open_now = {c.briefing_id: c for c in ranked}  # ranked holds open notices only
        order = [c for c in ranked if c.briefing_id in pinned]
        order += [open_now[i] for i in ids if i in open_now and i not in pinned]
        return order[:LIMIT], brief_date, brief_date < day

    def today(self, user_id: str) -> B.BriefingToday:
        self._guard(user_id)
        today = clock.today()
        rows = self.repo.notices(user_id)
        ranked = self._ranked(rows, today)
        if schedule.enabled():
            shown, brief_date, stale = self._daily(user_id, rows, ranked)
        else:
            shown, brief_date, stale = ranked[:LIMIT], today, False
        by_id = {row["briefing_id"]: row for row in rows}
        cards = [self._card(by_id[c.briefing_id], c, today) for c in shown]
        return B.BriefingToday(briefDate=brief_date.isoformat(), isStale=stale, briefings=cards)

    def make_list(self, user_id: str) -> int:
        """The daily job's step for one user: rank the current notices and save today's list. Returns its size."""
        today = clock.today()
        ids = self._saved_ids(self._ranked(self.repo.notices(user_id), today))
        self.repo.save_list(user_id, today, self.repo.profile_key(user_id), ids, schedule.settings()["keep_days"])
        return len(ids)

    def view(self, user_id: str, briefing_id: int) -> None:
        self._guard(user_id)
        row = self.repo.notice(briefing_id, user_id)
        if not row:
            raise ApiError(404, "NOT_FOUND", "카드를 찾을 수 없어요.")
        self.repo.set_interaction(user_id, briefing_id, viewed=True)
        if self.repo.stable_id(briefing_id):  # notices only: a chat pin is a question
            learning.record(user_id, row, "view", clock.today())

    def pin(self, user_id: str, briefing_id: int, pinned: bool) -> B.PinResponse:
        self._guard(user_id)
        row = self.repo.notice(briefing_id, user_id)
        if not row:
            raise ApiError(404, "NOT_FOUND", "카드를 찾을 수 없어요.")
        closed = row["deadline"] and row["deadline_certain"] and date.fromisoformat(row["deadline"]) < clock.today()
        if pinned and closed:
            raise ApiError(409, "DEADLINE_PASSED", "이미 마감된 카드는 고정할 수 없어요.")
        self.repo.set_interaction(user_id, briefing_id, pinned=pinned)
        if pinned and self.repo.stable_id(briefing_id):
            learning.record(user_id, row, "pin", clock.today())
        offsets = ["D-3", "D-1"] if pinned and row["deadline"] and row["deadline_certain"] else []
        return B.PinResponse(briefingId=briefing_id, isPinned=pinned, alertOffsets=offsets)

    def pin_from_chat(self, user_id: str, chat_id: int) -> C.ChatPinResponse:
        self._guard(user_id)
        from app.fakes import state  # chat answers live in the shared demo state (P1)

        chat = state.get(user_id).chats.get(chat_id)
        if not chat or not chat.get("deadline"):
            raise ApiError(404, "NOT_FOUND", "고정할 마감 정보가 없어요.")
        briefing_id = self.repo.insert_chat_pin(
            user_id,
            chat["question"][:40],
            "Ask Campus 답변에서 고정한 마감 정보예요.",
            date.fromisoformat(chat["deadline"]),
        )
        return C.ChatPinResponse(briefingId=briefing_id, isPinned=True)
