"""Small SQLite repository for seeded demo notices and user interactions."""

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from app.fakes import state as clock  # time helpers only: the same KST clock as the guide checklist
from app.features.notices.repo import REAL_ID_OFFSET
from app.shared import profile_store

from . import learning, real_notices, summary


def _today() -> date:
    return clock.today()


# Demo notices (labelled "synthetic"): (briefing_id, title, summary, deadline offset in days | None,
# deadline certain, target, interest, trend, guide card). Deadlines are days from *today* on every read, so
# a demo DB seeded on rehearsal day still shows the same D-days on presentation day (issue #1).
_SEEDED: tuple[tuple, ...] = (
    (5501, "2027학년도 1학기 국가장학금 신청", "신청 기간과 제출 서류를 미리 확인하세요.", 3, 1, 1, 0.8, 0.6, 2),
    (
        5502,
        "소프트웨어대학 학부 연구생 모집",
        "관심 연구실에서 첫 연구 경험을 시작해 보세요.",
        7,
        1,
        0.9,
        0.8,
        0.5,
        None,
    ),
    (
        5503,
        "겨울방학 글로벌 버디 프로그램",
        "교환학생과 언어·문화를 나누는 프로그램이에요.",
        12,
        0,
        0.5,
        0.7,
        0.4,
        None,
    ),
    (5504, "수강신청 안내 및 일정", "학년별 수강신청 일정과 책가방 사용법을 안내해요.", 20, 1, 0.8, 0.4, 0.8, 1),
    (5505, "교내 메이커스페이스 이용 안내", "장비 예약과 안전 교육 방법을 소개해요.", None, 0, 0.5, 0.5, 0.5, 3),
    *(
        (5600 + n, f"캠퍼스 생활 데모 공지 {n}", "시연용 안내입니다.", n + 15, 1, 0.4, 0.3, 0.3, None)
        for n in range(1, 8)
    ),
)
_SEED_OFFSET = {row[0]: row[3] for row in _SEEDED}


_BUSY_TIMEOUT_S = 10.0  # how long a writer waits for another writer on the shared SQLite file
_CHAT_PIN_START = 9001  # Ask Campus pins (title = the user's question) are private rows above the demo ids
# A row that is neither a demo notice nor a crawled one is a chat pin: only users with an interaction row see it.
_VISIBLE = f"(n.briefing_id IN ({','.join(map(str, _SEED_OFFSET))}) OR u.user_id IS NOT NULL)"


def _seed_deadline(briefing_id: int) -> str | None:
    offset = _SEED_OFFSET.get(briefing_id)
    return clock.day_offset(offset) if offset is not None else None


@dataclass(frozen=True)
class SavedList:
    """One user's Today's Pick for one day (daily mode): the order only; card text, D-day and pins stay live."""

    brief_date: date
    profile_key: str
    briefing_ids: tuple[int, ...]


def _live(row) -> dict:
    """A stored row with a seeded demo deadline moved to today's offset (other rows unchanged)."""
    out = dict(row)
    if out["briefing_id"] in _SEED_OFFSET:
        out["deadline"] = _seed_deadline(out["briefing_id"])
    return out


class BriefingRepository:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.getenv("CP_DB", "backend/demo.db"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=_BUSY_TIMEOUT_S)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS notices (
                    briefing_id INTEGER PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL,
                    source_url TEXT, deadline TEXT, deadline_certain INTEGER NOT NULL,
                    target_score REAL NOT NULL DEFAULT .5, interest_score REAL NOT NULL DEFAULT .5,
                    trend_score REAL NOT NULL DEFAULT .5, guide_card_id INTEGER
                );
                CREATE TABLE IF NOT EXISTS user_briefings (
                    user_id TEXT NOT NULL, briefing_id INTEGER NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0, viewed INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, briefing_id)
                );
                CREATE TABLE IF NOT EXISTS daily_briefings (
                    user_id TEXT NOT NULL, brief_date TEXT NOT NULL, profile_key TEXT NOT NULL,
                    briefing_ids TEXT NOT NULL, made_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, brief_date)
                );
                CREATE TABLE IF NOT EXISTS briefing_readers (user_id TEXT PRIMARY KEY, last_seen TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS notice_summaries (
                    text_key TEXT PRIMARY KEY, summary TEXT NOT NULL, topics TEXT NOT NULL,
                    problems TEXT NOT NULL, model TEXT NOT NULL, made_at TEXT NOT NULL
                );
            """)
            # Issue #8: check-and-seed is one write transaction, so concurrent first requests (threads or a second
            # server on the same file) wait for the first seeder and then see its rows instead of inserting again.
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0] == 0:
                self._seed(conn)

    def _seed(self, conn):
        conn.executemany(
            "INSERT OR IGNORE INTO notices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (i, title, summary, f"https://demo.skku.edu/notice/{i}", _seed_deadline(i), certain, *scores, guide)
                for i, title, summary, _, certain, *scores, guide in _SEEDED
            ],
        )

    @staticmethod
    def stable_id(briefing_id: int) -> bool:
        """Demo and crawled notices: shared by all users, ids fixed. Chat pins are private and never learned from."""
        return briefing_id in _SEED_OFFSET or briefing_id >= REAL_ID_OFFSET

    def onboarding_done(self, user_id: str) -> bool:
        # P4's memory database is the canonical owner of onboarding state. Keep
        # this read-only so briefing and profile can safely share one CP_DB file.
        profile = profile_store.get(user_id)
        return profile.onboarding_done if profile else not user_id.startswith("new-")

    def user_profile(self, user_id: str) -> dict:
        """Department and onboarding interests (P4 profile) plus learned topic weights (shared preference memory)."""
        profile = profile_store.get(user_id)
        out = {"department": profile.department, "interests": list(profile.interests)} if profile else {}
        learned = learning.tag_weights(user_id, _today())
        if learned:
            out["learned"] = learned
        return out

    @staticmethod
    def profile_key(user_id: str) -> str:
        """Department + onboarding interests: a saved list is remade when they change (learned weights are not part)."""
        profile = profile_store.get(user_id)
        data = [profile.department, sorted(profile.interests)] if profile else None
        return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]

    def saved_list(self, user_id: str, day: date) -> SavedList | None:
        """The newest list saved for `day` or an earlier day."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT brief_date, profile_key, briefing_ids FROM daily_briefings
                WHERE user_id=? AND brief_date<=? ORDER BY brief_date DESC LIMIT 1""",
                (user_id, day.isoformat()),
            ).fetchone()
        if row is None:
            return None
        return SavedList(date.fromisoformat(row[0]), row[1], tuple(json.loads(row[2])))

    def save_list(self, user_id: str, day: date, profile_key: str, briefing_ids: list[int], keep_days: int) -> None:
        made_at = datetime.now(clock.KST).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO daily_briefings VALUES (?, ?, ?, ?, ?)",
                (user_id, day.isoformat(), profile_key, json.dumps(briefing_ids), made_at),
            )
            conn.execute(
                "DELETE FROM daily_briefings WHERE user_id=? AND brief_date<?",
                (user_id, (day - timedelta(days=keep_days)).isoformat()),
            )

    def mark_seen(self, user_id: str, day: date) -> None:
        """Remember the user's last Today's Pick visit; writes at most once per user per day."""
        with self._connect() as conn:
            row = conn.execute("SELECT last_seen FROM briefing_readers WHERE user_id=?", (user_id,)).fetchone()
            if row is None or row[0] < day.isoformat():
                conn.execute(
                    """INSERT INTO briefing_readers VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET last_seen=excluded.last_seen""",
                    (user_id, day.isoformat()),
                )

    def active_users(self, since: date) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT user_id FROM briefing_readers WHERE last_seen>=? ORDER BY user_id", (since.isoformat(),)
            ).fetchall()
        return [row[0] for row in rows]

    @staticmethod
    def _norm(title: str) -> str:
        return "".join(title.split()).lower()

    @staticmethod
    def _personalized(seeded: list[dict], profile: dict) -> list[dict]:
        """Demo rows use the same department/interest rules as real ones, so one briefing is ranked one way."""
        rows = []
        for row in seeded:
            fields = real_notices.relevance_fields(row["title"], row["summary"], [], profile)
            if fields is not None:
                rows.append({**row, **fields})
        return rows

    def notices(self, user_id: str) -> list[dict]:
        with self._connect() as conn:
            seeded = [
                {**_live(r), "label": "synthetic", "posted_at": None, "collected_at": None, "updated_at": None}
                for r in conn.execute(
                    f"""SELECT n.*, COALESCE(u.pinned,0) pinned, COALESCE(u.viewed,0) viewed
                    FROM notices n LEFT JOIN user_briefings u ON u.briefing_id=n.briefing_id AND u.user_id=?
                    WHERE {_VISIBLE}""",
                    (user_id,),
                ).fetchall()
            ]
            profile = self.user_profile(user_id)
            real = real_notices.real_rows(profile, _today(), stored=self.stored_summaries())
            state = {
                r["briefing_id"]: (r["pinned"], r["viewed"])
                for r in conn.execute(
                    "SELECT briefing_id, pinned, viewed FROM user_briefings WHERE user_id=?", (user_id,)
                )
            }
        pinned_real = any(p and b >= REAL_ID_OFFSET for b, (p, _v) in state.items())
        if not real and not pinned_real:
            return seeded
        seeded = self._personalized(seeded, profile)
        for row in real:
            row["pinned"], row["viewed"] = state.get(row["briefing_id"], (0, 0))
        shown = {r["briefing_id"] for r in real}
        for briefing_id, (pinned, viewed) in state.items():  # a notice pinned from chat stays on the home
            if pinned and briefing_id >= REAL_ID_OFFSET and briefing_id not in shown:
                row = real_notices.real_row(briefing_id, _today(), stored=self.stored_summaries())
                if row is not None:  # ranked like any card; another department's notice still counts as pinned
                    fields = real_notices.relevance_fields(row["title"], row["summary"], [], profile) or {
                        "target_score": 0, "target_label": None, "interest_score": 0, "interest_label": None,
                    }  # fmt: skip
                    extra = {"trend_score": 0, "trend_label": None, "collected_at": None, "updated_at": None}
                    real.append({**row, **fields, **extra, "pinned": pinned, "viewed": viewed})
        urls = {r["source_url"] for r in real}
        titles = {self._norm(r["title"]) for r in real}
        kept = [r for r in seeded if r["source_url"] not in urls and self._norm(r["title"]) not in titles]
        return kept + real

    def notice(self, briefing_id: int, user_id: str | None = None):
        """The card `user_id` may view or pin: any demo or crawled notice, or the user's own chat pin.

        Without `user_id` (P3 chat tests) any stored row is returned; the API always passes the user.
        """
        if briefing_id >= REAL_ID_OFFSET:
            return real_notices.real_row(briefing_id, _today(), stored=self.stored_summaries())
        visible = _VISIBLE if user_id is not None else "1"
        with self._connect() as conn:
            row = conn.execute(
                f"""SELECT n.* FROM notices n
                LEFT JOIN user_briefings u ON u.briefing_id=n.briefing_id AND u.user_id=?
                WHERE n.briefing_id=? AND {visible}""",
                (user_id, briefing_id),
            ).fetchone()
        return _live(row) if row else None

    def stored_summaries(self) -> dict[str, summary.Stored]:
        """LLM card results by notice text (`summary.text_key`), made by the daily job (`llm_summary`)."""
        with self._connect() as conn:
            rows = conn.execute("SELECT text_key, summary, topics FROM notice_summaries").fetchall()
        return {r["text_key"]: summary.Stored(r["summary"], tuple(json.loads(r["topics"]))) for r in rows}

    def save_summary(self, text_key: str, text: str, topics: list[str], problems: list[str], model: str) -> None:
        made_at = datetime.now(clock.KST).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO notice_summaries VALUES (?, ?, ?, ?, ?, ?)",
                (text_key, text, json.dumps(topics, ensure_ascii=False), ",".join(problems), model, made_at),
            )

    def insert_chat_pin(self, user_id: str, title: str, summary: str, deadline: date) -> int:
        """A new private pinned card; ids are never reused, so a restart cannot hand one user's pin to another."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            briefing_id = max(
                _CHAT_PIN_START,
                conn.execute("SELECT COALESCE(MAX(briefing_id), 0) + 1 FROM notices").fetchone()[0],
            )
            conn.execute(
                "INSERT INTO notices(briefing_id,title,summary,source_url,deadline,deadline_certain) VALUES(?,?,?,?,?,1)",
                (briefing_id, title, summary, None, deadline.isoformat()),
            )
            conn.execute(
                "INSERT OR REPLACE INTO user_briefings(user_id,briefing_id,pinned,viewed) VALUES(?,?,1,0)",
                (user_id, briefing_id),
            )
        return briefing_id

    def insert_notice(self, briefing_id, title, summary, deadline, deadline_certain):
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO notices(briefing_id,title,summary,source_url,deadline,deadline_certain) VALUES(?,?,?,?,?,?)",
                (briefing_id, title, summary, None, deadline.isoformat() if deadline else None, int(deadline_certain)),
            )

    def set_interaction(self, user_id, briefing_id, *, pinned=None, viewed=None):
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO user_briefings(user_id,briefing_id,pinned,viewed) VALUES(?,?,?,?) ON CONFLICT(user_id,briefing_id) DO UPDATE SET pinned=COALESCE(?,pinned), viewed=COALESCE(?,viewed)",
                (
                    user_id,
                    briefing_id,
                    int(bool(pinned)),
                    int(bool(viewed)),
                    None if pinned is None else int(bool(pinned)),
                    None if viewed is None else int(bool(viewed)),
                ),
            )
