"""Safe, local-only iCalendar import for the beta experiment."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.errors import ApiError

from .provider import KST, AcademicEvent

MAX_BYTES = 1_000_000
MAX_EVENTS = 500
SOURCE = "user-imported ICS"
EVENT_TYPES = ("assignment_due", "exam", "personal")
_EXAM = re.compile(r"중간\s*고사|기말\s*고사|시험|\bexam\b|\bmidterm\b", re.IGNORECASE)
# A quiz has a submission deadline like an assignment; "시험" is for exams that happen at a set time.
_ASSIGNMENT = re.compile(r"과제|레포트|리포트|보고서|제출|퀴즈|\bquiz|\bassignment\b|\bhomework\b", re.IGNORECASE)


def classify(title: str, uid: str) -> str:
    """A first guess from the title (and Canvas's assignment UID prefix); the user can change it."""
    if _EXAM.search(title):
        return "exam"
    if uid.startswith("event-assignment") or _ASSIGNMENT.search(title):
        return "assignment_due"
    return "personal"


def recurring_count(raw: bytes) -> int:
    """VEVENTs with a repeat rule (only their first date is imported). VTIMEZONE rules do not count."""
    count, inside, found = 0, False, False
    for line in _unfold(raw.decode("utf-8-sig", errors="replace")):
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            inside, found = True, False
        elif upper == "END:VEVENT":
            count += inside and found
            inside = False
        elif inside and upper.startswith("RRULE"):
            found = True
    return count


def _unescape(value: str) -> str:
    return value.replace(r"\n", "\n").replace(r"\,", ",").replace(r"\;", ";").replace(r"\\", "\\")


def _unfold(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    output: list[str] = []
    for line in lines:
        if line.startswith((" ", "\t")) and output:
            output[-1] += line[1:]
        elif line:
            output.append(line)
    return output


def _property(line: str) -> tuple[str, dict[str, str], str] | None:
    if ":" not in line:
        return None
    head, value = line.split(":", 1)
    bits = head.split(";")
    name = bits[0].upper()
    params: dict[str, str] = {}
    for bit in bits[1:]:
        if "=" in bit:
            key, val = bit.split("=", 1)
            params[key.upper()] = val.strip('"')
    return name, params, value


def _is_date(value: str, params: dict[str, str]) -> bool:
    value = value.strip()
    # Some LMS exports write VALUE=DATE with a midnight time part; the day is what they mean.
    if params.get("VALUE", "").upper() == "DATE":
        return bool(re.fullmatch(r"\d{8}(T000000)?", value))
    return bool(re.fullmatch(r"\d{8}", value))


def _zone(name: str):
    """Named IANA zone; unknown or missing names are read as KST."""
    try:
        return ZoneInfo(name) if name else KST
    except (KeyError, ValueError, OSError):
        return KST


def _datetime(value: str, params: dict[str, str]) -> datetime:
    value = value.strip()
    if _is_date(value, params):
        return datetime.combine(date.fromisoformat(f"{value[:4]}-{value[4:6]}-{value[6:8]}"), time(), KST)
    if value.endswith("Z"):
        parsed = datetime.strptime(value[:-1], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    else:
        parsed = datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=_zone(params.get("TZID", "")))
    return parsed.astimezone(KST)


def _times(current: dict[str, tuple[dict[str, str], str]]) -> tuple[datetime, datetime]:
    """(start, due). An all-day DTEND is exclusive; without an end the event is due at its start (day end if all-day)."""
    start_params, start_value = current["DTSTART"]
    start = _datetime(start_value, start_params)
    end = current.get("DTEND") or current.get("DUE")
    if not _is_date(start_value, start_params):
        return start, _datetime(end[1], end[0]) if end else start
    last = start
    if end:
        # DTEND names the day after the last one; a VTODO-style DUE names the day itself.
        shift = timedelta(days=1) if "DTEND" in current else timedelta()
        last = max(start, _datetime(end[1], end[0]) - shift)
    return start, last.replace(hour=23, minute=59)


def parse_calendar(raw: bytes, user_id: str) -> tuple[list[AcademicEvent], set[str]]:
    """Events to store and UIDs the file marks as cancelled."""
    if len(raw) > MAX_BYTES:
        raise ApiError(413, "ICS_TOO_LARGE", "ICS 파일은 1MB 이하만 가져올 수 있어요.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ApiError(400, "ICS_INVALID", "UTF-8 ICS 파일만 가져올 수 있어요.") from exc
    lines = _unfold(text)
    if not lines or lines[0].strip().upper() != "BEGIN:VCALENDAR":
        raise ApiError(400, "ICS_INVALID", "iCalendar 형식의 파일이 아니에요.")
    events_by_uid: dict[str, AcademicEvent] = {}
    cancelled: set[str] = set()
    current: dict[str, tuple[dict[str, str], str]] | None = None
    nested = 0  # components inside a VEVENT (VALARM) must not overwrite its properties
    for line in lines:
        parsed = _property(line)
        if not parsed:
            continue
        name, params, value = parsed
        kind = value.strip().upper()
        if current is None:
            if name == "BEGIN" and kind == "VEVENT":
                current = {}
        elif name == "BEGIN":
            nested += 1
        elif name == "END" and nested:
            nested -= 1
        elif name == "END" and kind == "VEVENT":
            uid = _unescape(current.get("UID", ({}, ""))[1]).strip()
            if uid and current.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
                # A cancelled single occurrence must not remove the whole series.
                if "RECURRENCE-ID" not in current:
                    events_by_uid.pop(uid, None)
                    cancelled.add(uid)
            elif uid and "DTSTART" in current:
                try:
                    start, due = _times(current)
                except ValueError as exc:
                    raise ApiError(400, "ICS_INVALID", "날짜를 읽을 수 없는 일정이 있어요.") from exc
                cancelled.discard(uid)
                digest = hashlib.sha256(f"{user_id}:{uid}".encode()).hexdigest()[:24]
                events_by_uid[uid] = AcademicEvent(
                    event_id=f"ics:{digest}",
                    user_id=user_id,
                    event_type="personal",
                    title=_unescape(current.get("SUMMARY", ({}, "일정"))[1]).strip() or "일정",
                    description=_unescape(current.get("DESCRIPTION", ({}, ""))[1]),
                    start_at=start,
                    due_at=due,
                    source=SOURCE,
                    external_id=uid,
                    priority="normal",
                    visibility="private",
                    provenance="user_imported",
                )
            current = None
            if len(events_by_uid) + len(cancelled) > MAX_EVENTS:
                raise ApiError(400, "ICS_TOO_MANY_EVENTS", "ICS 파일은 500개 일정까지 가져올 수 있어요.")
        elif not nested:
            current[name] = (params, value)
    return list(events_by_uid.values()), cancelled
