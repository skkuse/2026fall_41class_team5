"""Private, synthetic campus social storage used only while CP_BETA is enabled."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.errors import ApiError
from app.features.memory import db

from . import freetime
from .provider import KST

MEETUP_KINDS = {"meal", "study", "hangout"}


class SocialService:
    _schema_db_path: str | None = None

    def __init__(self) -> None:
        self.ensure_schema()

    @classmethod
    def ensure_schema(cls) -> None:
        current_path = db.path()
        if cls._schema_db_path == current_path:
            return
        with db.LOCK:
            db.conn().executescript(
                """
                CREATE TABLE IF NOT EXISTS beta_social_profiles (
                  user_id TEXT PRIMARY KEY, nickname TEXT NOT NULL, avatar TEXT NOT NULL DEFAULT 'sun',
                  interests TEXT NOT NULL DEFAULT '[]', visibility TEXT NOT NULL DEFAULT 'private',
                  exchange_opt_in INTEGER NOT NULL DEFAULT 0, campus_id TEXT, building_id TEXT,
                  avatar_appearance TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS beta_social_meetups (
                  meetup_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, title TEXT NOT NULL, date TEXT NOT NULL,
                  time TEXT NOT NULL, campus TEXT NOT NULL, capacity INTEGER NOT NULL, interest_tags TEXT NOT NULL,
                  exchange INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'open'
                );
                CREATE TABLE IF NOT EXISTS beta_social_applications (
                  application_id TEXT PRIMARY KEY, meetup_id TEXT NOT NULL, applicant_id TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending', UNIQUE(meetup_id, applicant_id)
                );
                CREATE TABLE IF NOT EXISTS beta_social_blocks (
                  blocker_id TEXT NOT NULL, blocked_id TEXT NOT NULL, PRIMARY KEY(blocker_id, blocked_id)
                );
                CREATE TABLE IF NOT EXISTS beta_social_reports (
                  report_id TEXT PRIMARY KEY, reporter_id TEXT NOT NULL, target_id TEXT NOT NULL, reason TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS beta_social_friend_requests (
                  request_id TEXT PRIMARY KEY, requester_id TEXT NOT NULL, target_id TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL,
                  UNIQUE(requester_id, target_id)
                );
                CREATE TABLE IF NOT EXISTS beta_social_friendships (
                  user_id TEXT NOT NULL, friend_id TEXT NOT NULL, created_at TEXT NOT NULL,
                  PRIMARY KEY(user_id, friend_id)
                );
                CREATE TABLE IF NOT EXISTS beta_social_statuses (
                  status_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, preset TEXT, custom_text TEXT,
                  campus_id TEXT, building_id TEXT, visibility TEXT NOT NULL, selected_ids TEXT NOT NULL DEFAULT '[]',
                  expires_at TEXT NOT NULL, updated_at TEXT NOT NULL, self_reported INTEGER NOT NULL DEFAULT 1
                );
                """
            )
            # Existing beta databases predate the profile appearance/location fields.
            columns = {row["name"] for row in db.conn().execute("PRAGMA table_info(beta_social_profiles)")}
            for name, declaration in (
                ("campus_id", "TEXT"),
                ("building_id", "TEXT"),
                ("avatar_appearance", "TEXT NOT NULL DEFAULT '{}'"),
            ):
                if name not in columns:
                    db.conn().execute(f"ALTER TABLE beta_social_profiles ADD COLUMN {name} {declaration}")
            # 공강 meetups: kind, place, length, and the class a study is for (same-class study groups).
            columns = {row["name"] for row in db.conn().execute("PRAGMA table_info(beta_social_meetups)")}
            for name, declaration in (
                ("kind", "TEXT NOT NULL DEFAULT 'meal'"),
                ("place", "TEXT NOT NULL DEFAULT ''"),
                ("duration_min", "INTEGER NOT NULL DEFAULT 60"),
                ("course_code", "TEXT"),
                ("course_name", "TEXT"),
            ):
                if name not in columns:
                    db.conn().execute(f"ALTER TABLE beta_social_meetups ADD COLUMN {name} {declaration}")
            db.conn().execute(
                "CREATE TABLE IF NOT EXISTS beta_social_calendar (user_id TEXT NOT NULL, meetup_id TEXT NOT NULL, "
                "PRIMARY KEY(user_id, meetup_id))"
            )
            db.conn().commit()
            cls._schema_db_path = current_path

    @staticmethod
    def _now() -> datetime:
        """Korean time now; a method so tests can pin the clock."""
        return datetime.now(KST)

    @staticmethod
    def _starts_at(meetup: dict) -> datetime:
        """When the meetup begins. Dates and times are entered in Korean time."""
        return datetime.fromisoformat(f"{meetup['date']}T{meetup['time']}").replace(tzinfo=KST)

    @staticmethod
    def _json(value: str | None) -> list[str]:
        import json

        try:
            parsed = json.loads(value or "[]")
        except ValueError:
            parsed = []
        return [item for item in parsed if isinstance(item, str)]

    @staticmethod
    def _dump(value: object) -> str:
        import json

        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _blocked(a: str, b: str) -> bool:
        row = (
            db.conn()
            .execute(
                "SELECT 1 FROM beta_social_blocks WHERE (blocker_id=? AND blocked_id=?) OR (blocker_id=? AND blocked_id=?)",
                (a, b, b, a),
            )
            .fetchone()
        )
        return row is not None

    def profile(self, user_id: str) -> dict:
        self.ensure_schema()
        row = db.conn().execute("SELECT * FROM beta_social_profiles WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            return {
                "userId": user_id,
                "nickname": "",
                "avatar": "sun",
                "interests": [],
                "visibility": "private",
                "exchangeOptIn": False,
            }
        return self._profile_row(row)

    def own_profile(self, user_id: str) -> dict:
        """The signed-in user's profile with their own active status (None when expired or cleared)."""
        profile = self.profile(user_id)
        try:
            profile["status"] = self.user_status(user_id, user_id)
        except ApiError:
            profile["status"] = None
        return profile

    @staticmethod
    def _profile_row(row) -> dict:
        return {
            "userId": row["user_id"],
            "nickname": row["nickname"],
            "avatar": row["avatar"],
            "interests": SocialService._json(row["interests"]),
            "visibility": row["visibility"],
            "exchangeOptIn": bool(row["exchange_opt_in"]),
            "campusId": row["campus_id"],
            "buildingId": row["building_id"],
            "avatarAppearance": SocialService._json_object(row["avatar_appearance"]),
        }

    @staticmethod
    def _json_object(value: str | None) -> dict:
        import json

        try:
            parsed = json.loads(value or "{}")
        except ValueError:
            parsed = {}
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _location(value: object, label: str) -> str | None:
        result = str(value or "").strip() or None
        if result and (len(result) > 64 or re.fullmatch(r"[A-Za-z0-9_-]+", result) is None):
            raise ApiError(400, "VALIDATION_ERROR", f"{label}를 확인해 주세요.")
        return result

    def save_profile(self, user_id: str, body: dict) -> dict:
        self.ensure_schema()
        nickname = str(body.get("nickname", "")).strip()
        if not nickname or len(nickname) > 30:
            raise ApiError(400, "VALIDATION_ERROR", "닉네임을 입력해 주세요.")
        visibility = body.get("visibility", "private")
        if visibility not in {"private", "public"}:
            raise ApiError(400, "VALIDATION_ERROR", "공개 범위를 확인해 주세요.")
        interests = [str(x) for x in body.get("interests", []) if str(x).strip()][:10]
        campus_id = self._location(body.get("campusId"), "캠퍼스 ID")
        building_id = self._location(body.get("buildingId"), "건물 ID")
        appearance = body.get("avatarAppearance", {})
        # Keep profiles created by the first beta pass readable while storing the
        # renderer's normalized layer names going forward.
        if isinstance(appearance, dict):
            appearance = dict(appearance)
            if "skin" in appearance and "skinTone" not in appearance:
                appearance["skinTone"] = {"light": "peach", "medium": "sand", "dark": "deep"}.get(
                    appearance.pop("skin"), "peach"
                )
            if isinstance(appearance.get("glasses"), bool):
                appearance["glasses"] = "round" if appearance["glasses"] else "none"
        allowed_appearance = {
            "hairStyle": {"short", "bob", "long", "cap"},
            "hairColor": {"black", "brown", "auburn", "blue"},
            "skinTone": {"peach", "sand", "tan", "deep"},
            "outfit": {"hoodie", "cardigan", "jacket", "tee"},
            "bag": {"none", "tote", "backpack"},
            "glasses": {"none", "round", "square"},
        }
        if not isinstance(appearance, dict) or set(appearance) - set(allowed_appearance):
            raise ApiError(400, "VALIDATION_ERROR", "아바타 설정을 확인해 주세요.")
        if any(value not in allowed_appearance[key] for key, value in appearance.items()):
            raise ApiError(400, "VALIDATION_ERROR", "아바타 설정을 확인해 주세요.")
        with db.LOCK:
            db.conn().execute(
                "INSERT INTO beta_social_profiles(user_id,nickname,avatar,interests,visibility,exchange_opt_in,campus_id,building_id,avatar_appearance) VALUES(?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,avatar=excluded.avatar,interests=excluded.interests,visibility=excluded.visibility,exchange_opt_in=excluded.exchange_opt_in,campus_id=excluded.campus_id,building_id=excluded.building_id,avatar_appearance=excluded.avatar_appearance",
                (
                    user_id,
                    nickname,
                    str(body.get("avatar", "sun")),
                    self._dump(interests),
                    visibility,
                    int(bool(body.get("exchangeOptIn", False))),
                    campus_id,
                    building_id,
                    self._dump(appearance),
                ),
            )
            db.conn().commit()
        return self.profile(user_id)

    def create_meetup(self, user_id: str, body: dict) -> dict:
        self.ensure_schema()
        try:
            capacity = int(body.get("capacity", 0))
            datetime.fromisoformat(f"{body['date']}T{body['time']}")
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(400, "VALIDATION_ERROR", "밥약 정보를 확인해 주세요.") from exc
        if capacity < 1 or capacity > 30 or not body.get("title") or not body.get("campus"):
            raise ApiError(400, "VALIDATION_ERROR", "밥약 정보를 확인해 주세요.")
        kind = str(body.get("kind") or "meal")
        try:
            duration = int(body.get("durationMinutes") or 60)
        except (TypeError, ValueError) as exc:
            raise ApiError(400, "VALIDATION_ERROR", "모임 시간을 확인해 주세요.") from exc
        if kind not in MEETUP_KINDS or not 15 <= duration <= 240 or len(str(body["title"])) > 60:
            raise ApiError(400, "VALIDATION_ERROR", "모임 정보를 확인해 주세요.")
        course_code = body.get("courseCode") or None
        meetup_id = f"meetup:{uuid4().hex}"
        with db.LOCK:
            db.conn().execute(
                "INSERT INTO beta_social_meetups(meetup_id,owner_id,title,date,time,campus,capacity,interest_tags,"
                "exchange,status,kind,place,duration_min,course_code,course_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    meetup_id,
                    user_id,
                    str(body["title"]),
                    body["date"],
                    body["time"],
                    str(body["campus"]),
                    capacity,
                    self._dump(body.get("interestTags", [])),
                    int(bool(body.get("exchange", False))),
                    "open",
                    kind,
                    str(body.get("place") or "")[:40],
                    duration,
                    str(course_code)[:12] if course_code else None,
                    str(body.get("courseName") or "")[:40] or None,
                ),
            )
            db.conn().commit()
        return self.meetup(meetup_id)

    def meetup(self, meetup_id: str) -> dict:
        self.ensure_schema()
        row = db.conn().execute("SELECT * FROM beta_social_meetups WHERE meetup_id=?", (meetup_id,)).fetchone()
        if row is None:
            raise ApiError(404, "NOT_FOUND", "밥약을 찾을 수 없어요.")
        return {
            "meetupId": row["meetup_id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "date": row["date"],
            "time": row["time"],
            "campus": row["campus"],
            "capacity": row["capacity"],
            "interestTags": self._json(row["interest_tags"]),
            "exchange": bool(row["exchange"]),
            "status": row["status"],
            "kind": row["kind"],
            "place": row["place"],
            "durationMinutes": row["duration_min"],
            "courseCode": row["course_code"],
            "courseName": row["course_name"],
            "acceptedCount": db.conn()
            .execute(
                "SELECT COUNT(*) AS n FROM beta_social_applications WHERE meetup_id=? AND status='accepted'",
                (meetup_id,),
            )
            .fetchone()["n"],
        }

    def lounge(
        self, user_id: str, interest: str | None = None, exchange: bool = False, campus: str | None = None
    ) -> dict:
        self.ensure_schema()
        profiles = []
        for row in db.conn().execute("SELECT * FROM beta_social_profiles WHERE visibility='public'").fetchall():
            if row["user_id"] != user_id and self._blocked(user_id, row["user_id"]):
                continue
            if exchange and not row["exchange_opt_in"]:
                continue
            if interest and interest not in self._json(row["interests"]):
                continue
            profile = self._profile_row(row)
            try:
                status = self.user_status(user_id, row["user_id"])
            except ApiError:
                status = None
            profile["status"] = status
            profiles.append(profile)
        now = self._now()
        mine = {
            row["meetup_id"]: {"applicationId": row["application_id"], "status": row["status"]}
            for row in db.conn()
            .execute("SELECT * FROM beta_social_applications WHERE applicant_id=?", (user_id,))
            .fetchall()
        }
        meetups = []
        courses = freetime._draft(user_id)  # the requester's own classes only
        codes = {c.get("code") for c in courses}
        free_by_day: dict[str, list[tuple[int, int]]] = {}
        # Earlier days are gone from the list; today's started meetups stay visible as closed.
        for row in (
            db.conn()
            .execute(
                "SELECT * FROM beta_social_meetups WHERE status='open' AND date>=? ORDER BY date,time",
                (now.date().isoformat(),),
            )
            .fetchall()
        ):
            if self._blocked(user_id, row["owner_id"]):
                continue
            item = self.meetup(row["meetup_id"])
            if interest and interest not in item["interestTags"]:
                continue
            if exchange and not item["exchange"]:
                continue
            if campus and item["campus"] != campus:
                continue
            item["isPast"] = self._starts_at(item) <= now
            item["myApplication"] = mine.get(item["meetupId"])
            if item["date"] not in free_by_day:
                day = datetime.fromisoformat(item["date"]).date()
                free_by_day[item["date"]] = freetime.gaps(freetime.classes_on(user_id, day, courses))
            start = int(item["time"][:2]) * 60 + int(item["time"][3:5])
            item["fitsMyFreeTime"] = bool(courses) and freetime.fits(
                free_by_day[item["date"]], start, item["durationMinutes"]
            )
            item["sameClass"] = bool(item["courseCode"]) and item["courseCode"] in codes
            item["isMine"] = item["ownerId"] == user_id
            item["inCalendar"] = self._in_calendar(user_id, item["meetupId"])
            meetups.append(item)
        return {"profiles": profiles, "meetups": meetups}

    def apply(self, user_id: str, meetup_id: str) -> dict:
        self.ensure_schema()
        meetup = self.meetup(meetup_id)
        profile = db.conn().execute("SELECT nickname FROM beta_social_profiles WHERE user_id=?", (user_id,)).fetchone()
        if profile is None or not str(profile["nickname"]).strip():
            raise ApiError(400, "PROFILE_REQUIRED", "밥약 프로필을 먼저 설정해 주세요.")
        if meetup["ownerId"] == user_id:
            raise ApiError(400, "SELF_APPLICATION", "내 밥약에는 신청할 수 없어요.")
        if self._blocked(user_id, meetup["ownerId"]):
            raise ApiError(403, "FORBIDDEN", "차단한 사용자와는 상호작용할 수 없어요.")
        with db.LOCK:  # capacity check and insert are one step: two last-seat requests cannot both pass
            return self._apply_locked(user_id, meetup_id)

    def _apply_locked(self, user_id: str, meetup_id: str) -> dict:
        meetup = self.meetup(meetup_id)
        if meetup["status"] == "cancelled":
            raise ApiError(409, "CANCELLED", "취소된 모임이에요.")
        if meetup["status"] != "open":
            raise ApiError(409, "CLOSED", "모집이 종료된 밥약이에요.")
        if self._starts_at(meetup) <= self._now():
            raise ApiError(409, "EXPIRED", "지난 밥약에는 신청할 수 없어요.")
        existing = (
            db.conn()
            .execute(
                "SELECT 1 FROM beta_social_applications WHERE meetup_id=? AND applicant_id=?",
                (meetup_id, user_id),
            )
            .fetchone()
        )
        if existing is not None:
            raise ApiError(409, "DUPLICATE_APPLICATION", "이미 신청했어요.")
        count = (
            db.conn()
            .execute(
                "SELECT COUNT(*) AS n FROM beta_social_applications WHERE meetup_id=? AND status IN ('pending','accepted')",
                (meetup_id,),
            )
            .fetchone()["n"]
        )
        if count >= meetup["capacity"]:
            raise ApiError(409, "CAPACITY_FULL", "정원이 찼어요.")
        app_id = f"application:{uuid4().hex}"
        try:
            db.conn().execute(
                "INSERT INTO beta_social_applications VALUES(?,?,?,'pending')", (app_id, meetup_id, user_id)
            )
            db.conn().commit()
        except Exception as exc:
            db.conn().rollback()
            if "UNIQUE" in str(exc).upper():
                raise ApiError(409, "DUPLICATE_APPLICATION", "이미 신청했어요.") from exc
            raise
        return {"applicationId": app_id, "meetupId": meetup_id, "applicantId": user_id, "status": "pending"}

    def decide(self, user_id: str, meetup_id: str, application_id: str, status: str) -> dict:
        self.ensure_schema()
        meetup = self.meetup(meetup_id)
        if meetup["ownerId"] != user_id:
            raise ApiError(403, "FORBIDDEN", "작성자만 신청을 관리할 수 있어요.")
        if status not in {"accepted", "rejected"}:
            raise ApiError(400, "VALIDATION_ERROR", "신청 상태를 확인해 주세요.")
        with db.LOCK:
            row = (
                db.conn()
                .execute(
                    "SELECT * FROM beta_social_applications WHERE application_id=? AND meetup_id=?",
                    (application_id, meetup_id),
                )
                .fetchone()
            )
            if row is None:
                raise ApiError(404, "NOT_FOUND", "신청을 찾을 수 없어요.")
            if status == "accepted" and row["status"] != "accepted":
                current = self.meetup(meetup_id)
                if current["status"] == "cancelled":
                    raise ApiError(409, "CANCELLED", "취소된 모임이에요.")
                if current["acceptedCount"] >= current["capacity"]:
                    raise ApiError(409, "CAPACITY_FULL", "정원이 찼어요.")
            db.conn().execute(
                "UPDATE beta_social_applications SET status=? WHERE application_id=?", (status, application_id)
            )
            db.conn().commit()
        return {
            "applicationId": application_id,
            "meetupId": meetup_id,
            "applicantId": row["applicant_id"],
            "status": status,
        }

    def cancel(self, user_id: str, meetup_id: str, application_id: str) -> None:
        self.ensure_schema()
        with db.LOCK:
            row = (
                db.conn()
                .execute(
                    "SELECT applicant_id FROM beta_social_applications WHERE application_id=? AND meetup_id=?",
                    (application_id, meetup_id),
                )
                .fetchone()
            )
            if row is None or row["applicant_id"] != user_id:
                raise ApiError(404, "NOT_FOUND", "내 신청을 찾을 수 없어요.")
            db.conn().execute("DELETE FROM beta_social_applications WHERE application_id=?", (application_id,))
            db.conn().commit()

    def close(self, user_id: str, meetup_id: str) -> dict:
        self.ensure_schema()
        meetup = self.meetup(meetup_id)
        if meetup["ownerId"] != user_id:
            raise ApiError(403, "FORBIDDEN", "작성자만 모집을 종료할 수 있어요.")
        with db.LOCK:
            db.conn().execute("UPDATE beta_social_meetups SET status='closed' WHERE meetup_id=?", (meetup_id,))
            db.conn().commit()
        return self.meetup(meetup_id)

    def cancel_meetup(self, user_id: str, meetup_id: str) -> dict:
        """Owner cancels: nobody can apply or be accepted any more; calendar entries are removed."""
        self.ensure_schema()
        meetup = self.meetup(meetup_id)
        if meetup["ownerId"] != user_id:
            raise ApiError(403, "FORBIDDEN", "작성자만 모임을 취소할 수 있어요.")
        with db.LOCK:
            db.conn().execute("UPDATE beta_social_meetups SET status='cancelled' WHERE meetup_id=?", (meetup_id,))
            db.conn().execute("DELETE FROM beta_social_calendar WHERE meetup_id=?", (meetup_id,))
            db.conn().commit()
        return self.meetup(meetup_id)

    def my_meetups(self, user_id: str) -> dict:
        """Meetups I opened, with applicants' nicknames only (no timetable, no other profile fields)."""
        self.ensure_schema()
        out = []
        for row in (
            db.conn()
            .execute(
                "SELECT meetup_id FROM beta_social_meetups WHERE owner_id=? AND date>=? ORDER BY date,time",
                (user_id, self._now().date().isoformat()),
            )
            .fetchall()
        ):
            item = self.meetup(row["meetup_id"])
            item["applications"] = [
                {
                    "applicationId": a["application_id"],
                    "nickname": a["nickname"] or "닉네임 없음",
                    "status": a["status"],
                }
                for a in db.conn()
                .execute(
                    "SELECT a.application_id, a.status, p.nickname FROM beta_social_applications a "
                    "LEFT JOIN beta_social_profiles p ON p.user_id = a.applicant_id WHERE a.meetup_id=?",
                    (row["meetup_id"],),
                )
                .fetchall()
            ]
            item["inCalendar"] = self._in_calendar(user_id, item["meetupId"])
            out.append(item)
        return {"meetups": out}

    @staticmethod
    def _in_calendar(user_id: str, meetup_id: str) -> bool:
        return (
            db.conn()
            .execute("SELECT 1 FROM beta_social_calendar WHERE user_id=? AND meetup_id=?", (user_id, meetup_id))
            .fetchone()
            is not None
        )

    def add_to_calendar(self, user_id: str, meetup_id: str) -> dict:
        """Owner or an accepted member only. Adding twice keeps one entry."""
        self.ensure_schema()
        meetup = self.meetup(meetup_id)
        accepted = (
            db.conn()
            .execute(
                "SELECT 1 FROM beta_social_applications WHERE meetup_id=? AND applicant_id=? AND status='accepted'",
                (meetup_id, user_id),
            )
            .fetchone()
        )
        if meetup["ownerId"] != user_id and accepted is None:
            raise ApiError(403, "FORBIDDEN", "참여가 확정된 모임만 일정에 넣을 수 있어요.")
        if meetup["status"] == "cancelled":
            raise ApiError(409, "CANCELLED", "취소된 모임이에요.")
        with db.LOCK:
            db.conn().execute(
                "INSERT OR IGNORE INTO beta_social_calendar(user_id, meetup_id) VALUES(?,?)", (user_id, meetup_id)
            )
            db.conn().commit()
        return {"meetupId": meetup_id, "inCalendar": True}

    def calendar_events(self, user_id: str) -> list[dict]:
        """My calendar entries for meetups (title, start, end); used by the campus-life schedule."""
        self.ensure_schema()
        rows = (
            db.conn()
            .execute(
                "SELECT m.* FROM beta_social_calendar c JOIN beta_social_meetups m ON m.meetup_id = c.meetup_id "
                "WHERE c.user_id=? AND m.status != 'cancelled'",
                (user_id,),
            )
            .fetchall()
        )
        out = []
        for row in rows:
            start = datetime.fromisoformat(f"{row['date']}T{row['time']}").replace(tzinfo=KST)
            out.append(
                {
                    "meetupId": row["meetup_id"],
                    "title": f"[모임] {row['title']}",
                    "place": row["place"],
                    "start": start,
                    "end": start + timedelta(minutes=row["duration_min"]),
                }
            )
        return out

    def report(self, user_id: str, target_id: str, reason: str) -> None:
        self.ensure_schema()
        if not reason.strip():
            raise ApiError(400, "VALIDATION_ERROR", "신고 사유를 입력해 주세요.")
        db.conn().execute(
            "INSERT INTO beta_social_reports VALUES(?,?,?,?)",
            (f"report:{uuid4().hex}", user_id, target_id, reason[:500]),
        )
        db.conn().commit()

    def _are_friends(self, user_id: str, other_id: str) -> bool:
        return (
            db.conn()
            .execute("SELECT 1 FROM beta_social_friendships WHERE user_id=? AND friend_id=?", (user_id, other_id))
            .fetchone()
            is not None
        )

    def friend_requests(self, user_id: str) -> dict:
        self.ensure_schema()
        incoming = (
            db.conn()
            .execute(
                "SELECT * FROM beta_social_friend_requests WHERE target_id=? AND status='pending' ORDER BY created_at",
                (user_id,),
            )
            .fetchall()
        )
        outgoing = (
            db.conn()
            .execute(
                "SELECT * FROM beta_social_friend_requests WHERE requester_id=? AND status='pending' ORDER BY created_at",
                (user_id,),
            )
            .fetchall()
        )

        def row(item):
            return {
                "requestId": item["request_id"],
                "requesterId": item["requester_id"],
                "targetId": item["target_id"],
                "status": item["status"],
                "createdAt": item["created_at"],
            }

        return {"incoming": [row(item) for item in incoming], "outgoing": [row(item) for item in outgoing]}

    def request_friend(self, user_id: str, target_id: str) -> dict:
        self.ensure_schema()
        if not target_id or target_id == user_id:
            raise ApiError(400, "VALIDATION_ERROR", "자기 자신에게 친구 요청을 보낼 수 없어요.")
        if self._blocked(user_id, target_id):
            raise ApiError(403, "FORBIDDEN", "차단한 사용자와는 상호작용할 수 없어요.")
        if self._are_friends(user_id, target_id):
            raise ApiError(409, "ALREADY_FRIENDS", "이미 친구예요.")
        request_id = f"friend-request:{uuid4().hex}"
        now = datetime.now(UTC).isoformat()
        with db.LOCK:
            existing = (
                db.conn()
                .execute(
                    "SELECT status FROM beta_social_friend_requests WHERE requester_id=? AND target_id=?",
                    (user_id, target_id),
                )
                .fetchone()
            )
            reverse = (
                db.conn()
                .execute(
                    "SELECT status FROM beta_social_friend_requests WHERE requester_id=? AND target_id=?",
                    (target_id, user_id),
                )
                .fetchone()
            )
            if (existing and existing["status"] == "pending") or (reverse and reverse["status"] == "pending"):
                raise ApiError(409, "DUPLICATE_REQUEST", "처리 중인 친구 요청이 있어요.")
            db.conn().execute(
                "INSERT INTO beta_social_friend_requests VALUES(?,?,?,?,?)",
                (request_id, user_id, target_id, "pending", now),
            )
            db.conn().commit()
        return {
            "requestId": request_id,
            "requesterId": user_id,
            "targetId": target_id,
            "status": "pending",
            "createdAt": now,
        }

    def decide_friend(self, user_id: str, request_id: str, action: str) -> dict | None:
        self.ensure_schema()
        row = (
            db.conn().execute("SELECT * FROM beta_social_friend_requests WHERE request_id=?", (request_id,)).fetchone()
        )
        if row is None:
            raise ApiError(404, "NOT_FOUND", "친구 요청을 찾을 수 없어요.")
        if action == "cancel":
            if row["requester_id"] != user_id:
                raise ApiError(403, "FORBIDDEN", "요청자만 취소할 수 있어요.")
        elif row["target_id"] != user_id:
            raise ApiError(403, "FORBIDDEN", "받은 요청만 처리할 수 있어요.")
        if action == "cancel":
            with db.LOCK:
                db.conn().execute("DELETE FROM beta_social_friend_requests WHERE request_id=?", (request_id,))
                db.conn().commit()
            return None
        if action == "decline":
            with db.LOCK:
                db.conn().execute(
                    "UPDATE beta_social_friend_requests SET status='declined' WHERE request_id=?", (request_id,)
                )
                db.conn().commit()
            return {"requestId": request_id, "status": "declined"}
        with db.LOCK:
            # A conditional transition makes concurrent accept/decline deterministic.
            changed = (
                db.conn()
                .execute(
                    "UPDATE beta_social_friend_requests SET status='accepted' WHERE request_id=? AND status='pending'",
                    (request_id,),
                )
                .rowcount
            )
            if not changed:
                raise ApiError(409, "REQUEST_RESOLVED", "이미 처리된 요청이에요.")
            db.conn().executemany(
                "INSERT OR IGNORE INTO beta_social_friendships VALUES(?,?,?)",
                (
                    (row["requester_id"], row["target_id"], row["created_at"]),
                    (row["target_id"], row["requester_id"], row["created_at"]),
                ),
            )
            db.conn().commit()
        return {"requestId": request_id, "status": "accepted", "friendId": row["requester_id"]}

    def friends(self, user_id: str) -> dict:
        rows = (
            db.conn()
            .execute("SELECT friend_id FROM beta_social_friendships WHERE user_id=? ORDER BY friend_id", (user_id,))
            .fetchall()
        )
        return {"friends": [row["friend_id"] for row in rows if not self._blocked(user_id, row["friend_id"])]}

    def remove_friend(self, user_id: str, friend_id: str) -> None:
        with db.LOCK:
            changed = (
                db.conn()
                .execute(
                    "DELETE FROM beta_social_friendships WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)",
                    (user_id, friend_id, friend_id, user_id),
                )
                .rowcount
            )
            if not changed:
                raise ApiError(404, "NOT_FOUND", "친구를 찾을 수 없어요.")
            db.conn().commit()

    def status_create(self, user_id: str, body: dict) -> dict:
        self.ensure_schema()
        preset = body.get("preset")
        custom = str(body.get("customText", "")).strip() or None
        presets = {
            "같이 공부해요",
            "커피 한잔해요",
            "운동할 사람?",
            "이야기 나눠요",
            "집중하는 중",
            "수업 듣는 중",
            "과제 하는 중",
            "공부하는 중",
            "커피 마시는 중",
            "밥 먹는 중",
            "운동하는 중",
            "같이 밥 먹을 사람?",
            "만남 가능",
        }
        if preset and preset not in presets or not preset and not custom:
            raise ApiError(400, "VALIDATION_ERROR", "상태를 선택하거나 입력해 주세요.")
        if custom and len(custom) > 140:
            raise ApiError(400, "VALIDATION_ERROR", "상태 메시지는 140자 이내여야 해요.")
        visibility = body.get("visibility", "friends")
        if visibility not in {"public", "friends", "selected", "private"}:
            raise ApiError(400, "VALIDATION_ERROR", "공개 범위를 확인해 주세요.")
        selected = [str(x) for x in body.get("selectedFriendIds", [])]
        if visibility == "selected" and any(not self._are_friends(user_id, friend) for friend in selected):
            raise ApiError(403, "FORBIDDEN", "친구에게만 상태를 공유할 수 있어요.")
        now = datetime.now(UTC)
        expires_raw = body.get("expiresAt")
        try:
            expires = (
                datetime.fromisoformat(expires_raw.replace("Z", "+00:00")) if expires_raw else now + timedelta(hours=8)
            )
        except (AttributeError, ValueError) as exc:
            raise ApiError(400, "VALIDATION_ERROR", "만료 시각을 확인해 주세요.") from exc
        if expires.tzinfo is None or expires <= now or expires > now + timedelta(days=7):
            raise ApiError(400, "VALIDATION_ERROR", "상태 만료는 7일 이내여야 해요.")
        updated = now.isoformat()
        status_id = f"status:{uuid4().hex}"
        campus_id = self._location(body.get("campusId"), "캠퍼스 ID")
        building_id = self._location(body.get("buildingId"), "건물 ID")
        with db.LOCK:
            db.conn().execute(
                "UPDATE beta_social_statuses SET expires_at=? WHERE user_id=? AND expires_at>?",
                (now.isoformat(), user_id, now.isoformat()),
            )
            db.conn().execute(
                "INSERT INTO beta_social_statuses(status_id,user_id,preset,custom_text,campus_id,building_id,visibility,selected_ids,expires_at,updated_at,self_reported) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    status_id,
                    user_id,
                    preset,
                    custom,
                    campus_id,
                    building_id,
                    visibility,
                    self._dump(selected),
                    expires.isoformat(),
                    updated,
                    1,
                ),
            )
            db.conn().commit()
        return self._status_row(
            db.conn().execute("SELECT * FROM beta_social_statuses WHERE status_id=?", (status_id,)).fetchone()
        )

    def _status_row(self, row) -> dict:
        return {
            "statusId": row["status_id"],
            "userId": row["user_id"],
            "preset": row["preset"],
            "customText": row["custom_text"],
            "campusId": row["campus_id"],
            "buildingId": row["building_id"],
            "visibility": row["visibility"],
            "expiresAt": row["expires_at"],
            "updatedAt": row["updated_at"],
            "selfReported": bool(row["self_reported"]),
        }

    def user_status(self, viewer_id: str, target_id: str) -> dict:
        row = (
            db.conn()
            .execute(
                "SELECT * FROM beta_social_statuses WHERE user_id=? ORDER BY updated_at DESC LIMIT 1", (target_id,)
            )
            .fetchone()
        )
        if row is None or datetime.fromisoformat(row["expires_at"]) <= datetime.now(UTC):
            raise ApiError(404, "NOT_FOUND", "활성 상태가 없어요.")
        if viewer_id != target_id and (
            self._blocked(viewer_id, target_id)
            or row["visibility"] == "private"
            or row["visibility"] == "friends"
            and not self._are_friends(viewer_id, target_id)
            or row["visibility"] == "selected"
            and viewer_id not in self._json(row["selected_ids"])
        ):
            raise ApiError(403, "FORBIDDEN", "이 상태를 볼 수 없어요.")
        return self._status_row(row)

    def update_status(self, user_id: str, status_id: str, body: dict) -> dict:
        self.ensure_schema()
        row = db.conn().execute("SELECT * FROM beta_social_statuses WHERE status_id=?", (status_id,)).fetchone()
        if row is None:
            raise ApiError(404, "NOT_FOUND", "상태를 찾을 수 없어요.")
        if row["user_id"] != user_id:
            raise ApiError(403, "FORBIDDEN", "내 상태만 수정할 수 있어요.")
        current = self._status_row(row)
        merged = {
            "preset": body.get("preset", current["preset"]),
            "customText": body.get("customText", current["customText"]),
            "campusId": body.get("campusId", current["campusId"]),
            "buildingId": body.get("buildingId", current["buildingId"]),
            "visibility": body.get("visibility", current["visibility"]),
            "selectedFriendIds": body.get("selectedFriendIds", self._json(row["selected_ids"])),
            "expiresAt": body.get("expiresAt", current["expiresAt"]),
        }
        self.status_create(user_id, merged)
        with db.LOCK:
            db.conn().execute("DELETE FROM beta_social_statuses WHERE status_id=?", (status_id,))
            db.conn().commit()
        return self.user_status(user_id, user_id)

    def delete_status(self, user_id: str, status_id: str) -> None:
        self.ensure_schema()
        with db.LOCK:
            row = (
                db.conn().execute("SELECT user_id FROM beta_social_statuses WHERE status_id=?", (status_id,)).fetchone()
            )
            if row is None:
                raise ApiError(404, "NOT_FOUND", "상태를 찾을 수 없어요.")
            if row["user_id"] != user_id:
                raise ApiError(403, "FORBIDDEN", "내 상태만 삭제할 수 있어요.")
            db.conn().execute("DELETE FROM beta_social_statuses WHERE status_id=?", (status_id,))
            db.conn().commit()

    def block(self, user_id: str, target_id: str) -> None:
        self.ensure_schema()
        if user_id == target_id:
            raise ApiError(400, "VALIDATION_ERROR", "자기 자신은 차단할 수 없어요.")
        with db.LOCK:
            db.conn().execute("INSERT OR IGNORE INTO beta_social_blocks VALUES(?,?)", (user_id, target_id))
            db.conn().execute(
                "DELETE FROM beta_social_friendships WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)",
                (user_id, target_id, target_id, user_id),
            )
            db.conn().execute(
                "DELETE FROM beta_social_friend_requests WHERE (requester_id=? AND target_id=?) OR (requester_id=? AND target_id=?)",
                (user_id, target_id, target_id, user_id),
            )
            db.conn().commit()


social_service = SocialService()
