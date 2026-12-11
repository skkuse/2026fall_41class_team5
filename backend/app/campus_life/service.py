"""Unified Today rules and per-user personal-event storage for the beta."""

import os
import sqlite3
from datetime import datetime
from threading import RLock
from uuid import uuid4

from app.errors import ApiError
from app.features.timetable.beta import BetaTimetableService

from .ics import EVENT_TYPES, SOURCE, classify, parse_calendar, recurring_count
from .provider import KST, AcademicEvent, MockProvider


class CampusLifeService:
    def __init__(self, provider: MockProvider | None = None):
        self.provider = provider or MockProvider()
        self._personal: dict[str, dict[str, AcademicEvent]] = {}
        self._lock = RLock()

    @staticmethod
    def _db_path() -> str:
        return os.getenv("CP_DB") or "dev.sqlite"

    def _ensure_db(self, con: sqlite3.Connection) -> None:
        con.execute("""CREATE TABLE IF NOT EXISTS beta_ics_events (
            user_id TEXT NOT NULL, external_id TEXT NOT NULL, event_id TEXT NOT NULL,
            title TEXT NOT NULL, description TEXT NOT NULL, start_at TEXT NOT NULL,
            due_at TEXT, PRIMARY KEY (user_id, external_id))""")
        # Kept apart from the events so re-importing a file does not undo the user's choice.
        con.execute("""CREATE TABLE IF NOT EXISTS beta_ics_types (
            user_id TEXT NOT NULL, external_id TEXT NOT NULL, event_type TEXT NOT NULL,
            PRIMARY KEY (user_id, external_id))""")

    def _ics_events(self, user_id: str) -> list[AcademicEvent]:
        with sqlite3.connect(self._db_path()) as con:
            self._ensure_db(con)
            rows = con.execute("SELECT * FROM beta_ics_events WHERE user_id = ?", (user_id,)).fetchall()
            chosen = dict(
                con.execute("SELECT external_id, event_type FROM beta_ics_types WHERE user_id = ?", (user_id,))
            )
        return [
            AcademicEvent(
                row[2],
                user_id,
                chosen.get(row[1]) or classify(row[3], row[1]),
                row[3],
                row[4],
                datetime.fromisoformat(row[5]),
                datetime.fromisoformat(row[6]) if row[6] else None,
                SOURCE,
                row[1],
                "normal",
                "private",
                "user_imported",
            )
            for row in rows
        ]

    @staticmethod
    def _status(event: AcademicEvent, now: datetime) -> str:
        if event.due_at is None:
            return "upcoming" if event.start_at >= now else "past"
        if event.due_at < now:
            return "overdue"
        if event.due_at.date() == now.date():
            return "due_today"
        return "upcoming"

    @staticmethod
    def _dedup(events: list[AcademicEvent]) -> list[AcademicEvent]:
        seen: set[tuple[str, str | None]] = set()
        output = []
        for event in events:
            key = (event.event_type, event.external_id or event.event_id)
            if key in seen:
                continue
            seen.add(key)
            output.append(event)
        return output

    def _all(self, user_id: str) -> list[AcademicEvent]:
        with self._lock:
            return self._dedup(
                self.provider.events(user_id)
                + list(self._personal.get(user_id, {}).values())
                + self._ics_events(user_id)
                + self._draft_classes(user_id)
                + self._meetup_events(user_id)
            )

    @staticmethod
    def _meetup_events(user_id: str) -> list[AcademicEvent]:
        """공강 meetups the user put in their calendar (owner or accepted member); stored, so they survive restarts."""
        from .social import social_service

        try:
            rows = social_service.calendar_events(user_id)
        except Exception:  # noqa: BLE001 - the plaza tables are optional for the schedule
            return []
        return [
            AcademicEvent(
                event_id=f"meetup-cal:{r['meetupId']}",
                user_id=user_id,
                event_type="personal",
                title=r["title"],
                description=r["place"] or "",
                start_at=r["start"],
                due_at=r["end"],
                source="campus-pilot",
                external_id=None,
                priority="normal",
                visibility="private",
                provenance="user_created",
            )  # fmt: skip
            for r in rows
        ]

    @staticmethod
    def _draft_classes(user_id: str) -> list[AcademicEvent]:
        """Today's sessions from the user's saved beta draft timetable (read-only; KST weekday)."""
        draft = BetaTimetableService().draft(user_id)
        now = datetime.now(KST)
        weekday = "월화수목금토일"[now.weekday()]
        events = []
        for course in draft["items"]:
            for block in course["times"]:
                if block["day"] != weekday:
                    continue
                hour, minute = map(int, block["start"].split(":"))
                start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                place = course.get("room") or "강의실 정보 없음"
                events.append(
                    AcademicEvent(
                        event_id=f"draft:{course['id']}:{block['start']}",
                        user_id=user_id,
                        event_type="timetable",
                        title=course["name"],
                        description=f"{block['start']}–{block['end']} · {place}",
                        start_at=start,
                        due_at=None,
                        source=draft["source"],
                        external_id=f"{course['id']}:{block['start']}",
                        priority="normal",
                        visibility="private",
                        provenance="user_selected",
                    )
                )
        return events

    def import_ics(self, user_id: str, raw: bytes) -> tuple[int, int]:
        """(stored, removed). Events missing from a later file stay: the file may be a partial window."""
        imported, cancelled = parse_calendar(raw, user_id)
        with sqlite3.connect(self._db_path()) as con:
            self._ensure_db(con)
            con.executemany(
                """INSERT OR REPLACE INTO beta_ics_events
                (user_id, external_id, event_id, title, description, start_at, due_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        e.user_id,
                        e.external_id,
                        e.event_id,
                        e.title,
                        e.description,
                        e.start_at.isoformat(),
                        e.due_at.isoformat() if e.due_at else None,
                    )
                    for e in imported
                ],
            )
            removed = con.executemany(
                "DELETE FROM beta_ics_events WHERE user_id = ? AND external_id = ?",
                [(user_id, uid) for uid in cancelled],
            ).rowcount
            con.executemany(
                "DELETE FROM beta_ics_types WHERE user_id = ? AND external_id = ?",
                [(user_id, uid) for uid in cancelled],
            )
        return len(imported), max(removed, 0)

    @staticmethod
    def recurring(raw: bytes) -> int:
        return recurring_count(raw)

    def set_imported_type(self, user_id: str, event_id: str, event_type: object) -> dict:
        if event_type not in EVENT_TYPES:
            raise ApiError(400, "VALIDATION_ERROR", "과제, 시험, 개인 일정 중에서 골라 주세요.")
        with sqlite3.connect(self._db_path()) as con:
            self._ensure_db(con)
            row = con.execute(
                "SELECT external_id FROM beta_ics_events WHERE user_id = ? AND event_id = ?", (user_id, event_id)
            ).fetchone()
            if row is None:
                raise ApiError(404, "NOT_FOUND", "가져온 일정을 찾을 수 없어요.")
            con.execute("INSERT OR REPLACE INTO beta_ics_types VALUES (?, ?, ?)", (user_id, row[0], event_type))
        return {"eventId": event_id, "eventType": event_type}

    def delete_imported(self, user_id: str) -> int:
        with sqlite3.connect(self._db_path()) as con:
            self._ensure_db(con)
            cursor = con.execute("DELETE FROM beta_ics_events WHERE user_id = ?", (user_id,))
            con.execute("DELETE FROM beta_ics_types WHERE user_id = ?", (user_id,))
            return cursor.rowcount

    def today(self, user_id: str) -> list[dict]:
        now = datetime.now(KST)
        events = sorted(self._all(user_id), key=lambda e: (e.due_at or e.start_at, e.title))
        return [self._serialize(event, self._status(event, now)) for event in events]

    @staticmethod
    def _serialize(event: AcademicEvent, status: str) -> dict:
        return {
            "eventId": event.event_id,
            "userId": event.user_id,
            "eventType": event.event_type,
            "title": event.title,
            "description": event.description,
            "startAt": event.start_at.isoformat(),
            "dueAt": event.due_at.isoformat() if event.due_at else None,
            "source": event.source,
            "externalId": event.external_id,
            "status": status,
            "priority": event.priority,
            "visibility": event.visibility,
            "provenance": event.provenance,
        }

    def create(self, user_id: str, payload: dict, event_id: str | None = None) -> dict:
        start = self._parse(payload.get("startAt"))
        due = self._parse(payload.get("dueAt")) if payload.get("dueAt") else None
        if not payload.get("title") or start is None:
            raise ApiError(400, "VALIDATION_ERROR", "제목과 시작 시각이 필요해요.")
        event = AcademicEvent(
            event_id=event_id or f"personal:{uuid4().hex}",
            user_id=user_id,
            event_type="personal",
            title=str(payload["title"]),
            description=str(payload.get("description", "")),
            start_at=start,
            due_at=due,
            source="campus-pilot",
            external_id=None,
            priority=str(payload.get("priority", "normal")),
            visibility="private",
            provenance="user_created",
        )
        with self._lock:
            self._personal.setdefault(user_id, {})[event.event_id] = event
        return self._serialize(event, self._status(event, start))

    def delete(self, user_id: str, event_id: str) -> None:
        with self._lock:
            if event_id not in self._personal.get(user_id, {}):
                raise ApiError(404, "NOT_FOUND", "개인 일정을 찾을 수 없어요.")
            del self._personal[user_id][event_id]

    def update(self, user_id: str, event_id: str, payload: dict) -> dict:
        with self._lock:
            if event_id not in self._personal.get(user_id, {}):
                raise ApiError(404, "NOT_FOUND", "개인 일정을 찾을 수 없어요.")
            del self._personal[user_id][event_id]
        return self.create(user_id, payload, event_id)

    @staticmethod
    def _parse(value: str | None) -> datetime | None:
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ApiError(400, "VALIDATION_ERROR", "날짜 형식이 올바르지 않아요.") from exc
        if parsed.tzinfo is None:
            raise ApiError(400, "VALIDATION_ERROR", "Asia/Seoul 시간대가 필요해요.")
        return parsed
