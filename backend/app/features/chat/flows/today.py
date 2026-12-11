"""Flow D: "나 오늘 뭐 해야 해?" -> this user's classes (saved draft timetable) and imported .ics items on the KST day.

Facts come only from code and the user's own data: classes from `BetaTimetableService.draft` (the timetable the
student saved), items from `CampusLifeService.today` (imported .ics and events the student added; the synthetic
mock-provider events are not the student's and are left out). No LLM. A date-only (all-day) item has no time and is
shown as such, never as 00:00/23:59. `ctx.state` keeps only the date shown, for "과제만" / "제일 급한" / "내일은?".
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.campus_life.provider import KST

from .base import FlowContext, FlowReply

_TODAY = re.compile(r"오늘|today", re.I)
_TOPIC = re.compile(r"일정|할\s*일|뭐\s*해야|해야\s*(?:할|하는|돼|되)|수업|강의|마감|과제|시험|스케줄|schedule", re.I)
_OTHER = re.compile(r"공지|장학|동아리|모집|학식|식단|메뉴|날씨|셔틀|버스|도서관|졸업|시간표\s*(?:짜|만들|추천|설계)")
_ASSIGN = re.compile(r"과제|급한|마감|숙제|레포트|리포트")
_CLASSES = re.compile(r"수업만|수업은|강의만|강의는")
_TOMORROW = re.compile(r"내일")

_KIND = {"timetable": "수업", "assignment_due": "과제", "exam": "시험", "personal": "개인 일정"}
_DAYS = "월화수목금토일"
_UPCOMING_DAYS = 7
_UPCOMING_MAX = 5
TIMETABLE_SOURCE = ("내 시간표 (저장한 시간표)", "app:/timetable")
ICS_SOURCE = ("가져온 캘린더 (.ics)", "app:/campus-life")
MIXED_SOURCE = ("내 일정 (가져온 .ics·직접 추가한 일정)", "app:/campus-life")
_ADD_TIMETABLE = "수업: **시간표** 화면에서 과목을 담아 시간표를 저장해 주세요."
_ADD_ICS = "과제·시험: **일정 관리** 화면에서 학교 캘린더(.ics) 파일을 가져와 주세요."


@dataclass(frozen=True)
class _Item:
    title: str
    kind: str  # key of _KIND
    start: datetime
    end: datetime
    all_day: bool
    cite: int  # 1-based index into sources

    @property
    def sort_key(self) -> tuple:
        # all-day items have no time: after the timed ones of the same day
        moment = self.end if self.kind == "assignment_due" else self.start
        return (moment.date(), self.all_day, moment.time(), self.title)

    def when(self) -> str:
        if self.all_day:
            return "시간 정보 없음" if self.kind == "assignment_due" else "하루 종일"
        if self.kind == "assignment_due":
            return f"{self.end:%H:%M} 마감"
        if self.end > self.start and self.end.date() == self.start.date():
            return f"{self.start:%H:%M}–{self.end:%H:%M}"
        return f"{self.start:%H:%M}"


def _label(day: date) -> str:
    return f"{day.month}월 {day.day}일({_DAYS[day.weekday()]})"


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value).astimezone(KST) if value else None


class TodayFlow:
    name = "today"

    def __init__(self, service=None, now: Callable[[], datetime] | None = None):
        self._service = service
        self._now = now or (lambda: datetime.now(KST))

    # --- routing -------------------------------------------------------------------------------------------------
    def starts(self, text: str) -> bool:
        return bool(_TODAY.search(text) and _TOPIC.search(text) and not _OTHER.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        started = self.starts(text)
        followup = ctx.active and bool(_ASSIGN.search(text) or _CLASSES.search(text) or _TOMORROW.search(text))
        if not (started or followup) or (not started and _OTHER.search(text)):
            return None
        if started:
            day = ctx.today
        else:
            try:
                day = date.fromisoformat(ctx.state.get("date") or ctx.today.isoformat())
            except ValueError:
                day = ctx.today
            if _TOMORROW.search(text):
                day += timedelta(days=1)
        ctx.state["date"] = day.isoformat()
        classes, items, has_draft, has_events, sources = self._load(ctx.user_id, day)
        if _ASSIGN.search(text) and (not started or "만" in text or "급한" in text):
            return self._assignments(day, ctx.today, items, has_events, sources)
        if _CLASSES.search(text):
            return self._classes_only(day, classes, has_draft, sources)
        return self._overview(day, ctx.today, classes, items, has_draft, has_events, sources)

    # --- data ----------------------------------------------------------------------------------------------------
    def _campus(self):
        if self._service is None:
            from app.campus_life.router import service  # the app's singleton: also sees events added in the UI

            self._service = service
        return self._service

    @staticmethod
    def _draft(user_id: str) -> list[dict]:
        from app.campus_life import service as campus_service

        return campus_service.BetaTimetableService().draft(user_id)["items"]

    def _load(self, user_id: str, day: date):
        courses = self._draft(user_id)
        events = [e for e in self._campus().today(user_id) if e.get("provenance") in ("user_imported", "user_created")]
        sources: list[tuple[str, str]] = []
        if courses:
            sources.append(TIMETABLE_SOURCE)
        if events:
            mixed = any(e["provenance"] == "user_created" for e in events)
            sources.append(MIXED_SOURCE if mixed else ICS_SOURCE)
        cls_cite, ev_cite = 1, len(sources)
        classes = []
        weekday = _DAYS[day.weekday()]
        for course in courses:
            for block in course.get("times") or []:
                if block.get("day") != weekday:
                    continue
                start = datetime.combine(day, time.fromisoformat(block["start"]), KST)
                end = datetime.combine(day, time.fromisoformat(block["end"]), KST)
                classes.append(_Item(course["name"], "timetable", start, end, False, cls_cite))
        items = []
        for e in events:
            start = _parse(e["startAt"])
            end = _parse(e.get("dueAt")) or start
            if start is None:
                continue
            # the .ics importer stores a date-only event as 00:00 .. 23:59 of its last day
            all_day = start.time() == time(0, 0) and end.time() == time(23, 59) and end > start
            kind = e.get("eventType") if e.get("eventType") in _KIND else "personal"
            items.append(_Item(e["title"], kind, start, end, all_day, ev_cite))
        return classes, items, bool(courses), bool(events), sources

    @staticmethod
    def _on(day: date, items: list[_Item]) -> list[_Item]:
        def hit(i: _Item) -> bool:
            if i.kind == "assignment_due":
                return i.end.date() == day
            return i.start.date() <= day <= i.end.date()

        return sorted((i for i in items if hit(i)), key=lambda i: i.sort_key)

    def _passed(self, item: _Item) -> bool:
        return not item.all_day and item.end < self._now()

    # --- answers -------------------------------------------------------------------------------------------------
    @staticmethod
    def _when_word(day: date, today: date) -> str:
        word = {0: "오늘", 1: "내일"}.get((day - today).days)
        plain = f"{day.month}월 {day.day}일 {_DAYS[day.weekday()]}요일"
        return f"{word}({plain})" if word else plain

    @staticmethod
    def _table(rows: list[_Item], with_date: bool = False) -> list[str]:
        out = ["| 시간 | 일정 | 종류 |", "|---|---|---|"]
        for i in rows:
            moment = i.end if i.kind == "assignment_due" else i.start
            when = (f"{_label(moment.date())} " if with_date else "") + i.when()
            out.append(f"| {when} | {i.title} [{i.cite}] | {_KIND[i.kind]} |")
        return out

    @staticmethod
    def _missing(has_draft: bool, has_events: bool) -> list[str]:
        lines = []
        if not has_draft:
            lines.append(f"- 저장한 시간표가 없어 수업은 확인하지 못했어요. {_ADD_TIMETABLE}")
        if not has_events:
            lines.append(f"- 가져온 캘린더(.ics)가 없어 과제·시험 마감은 확인하지 못했어요. {_ADD_ICS}")
        return lines

    def _reply(self, text: str, status, sources, deadline=None, tools=None) -> FlowReply:
        calls = {"llm": "none", "tools": tools or ["campus_life.today", "timetable.draft"]}
        return FlowReply(text, status, list(sources), deadline, calls)

    def _nothing(self) -> FlowReply:
        text = "\n".join(
            [
                "아직 오늘 일정을 알려 드릴 자료가 없어요. 저장한 시간표도, 가져온 캘린더(.ics)도 없어요.",
                "",
                f"- {_ADD_TIMETABLE}",
                f"- {_ADD_ICS}",
                "",
                "추가한 뒤 다시 물어보면 오늘 수업과 마감을 정리해 드릴게요.",
            ]
        )
        return self._reply(text, "held", [])

    def _overview(self, day, today, classes, items, has_draft, has_events, sources) -> FlowReply:
        if not has_draft and not has_events:
            return self._nothing()
        todays = self._on(day, items)
        rows = sorted(classes + todays, key=lambda i: i.sort_key)
        when = self._when_word(day, today)
        counts = [f"수업 {len(classes)}개"] if has_draft else []
        for kind, word in (("assignment_due", "마감 과제"), ("exam", "시험"), ("personal", "개인 일정")):
            n = sum(i.kind == kind for i in todays)
            if n or (kind == "assignment_due" and has_events):
                counts.append(f"{word} {n}개")
        if rows:
            found = ", ".join(c for c in counts if not c.endswith(" 0개"))
            lines = [f"{when} " + ("수업은 없고 " if has_draft and not classes else "") + found + "가 있어요."]
        else:
            lines = [f"{when}에는 확인된 수업이나 마감이 없어요."]
        if rows:
            lines += ["", *self._table(rows)]
        missing = self._missing(has_draft, has_events)
        if missing:
            lines += ["", *missing]
        lines.append("")
        if any(i.kind == "assignment_due" for i in todays):
            lines.append(
                '다음으로 "과제만 보여줘. 제일 급한 게 뭐야?"라고 물어보면 마감이 가까운 순서로 정리해 드릴게요.'
            )
        else:
            lines.append('"과제만 보여줘"라고 물어보면 다가오는 과제 마감을 확인해 드릴게요.')
        return self._reply("\n".join(lines), "answered", sources)

    def _classes_only(self, day, classes, has_draft, sources) -> FlowReply:
        if not has_draft:
            text = f"저장한 시간표가 없어 수업을 확인할 수 없어요.\n\n- {_ADD_TIMETABLE}"
            return self._reply(text, "held", [], tools=["timetable.draft"])
        rows = sorted(classes, key=lambda i: i.sort_key)
        head = f"{_label(day)} 수업은 {len(rows)}개예요." if rows else f"{_label(day)}에는 수업이 없어요."
        lines = [head] + (["", *self._table(rows)] if rows else [])
        return self._reply("\n".join(lines), "answered", sources[:1], tools=["timetable.draft"])

    def _assignments(self, day, today, items, has_events, sources) -> FlowReply:
        if not has_events:
            text = f"가져온 캘린더(.ics)가 없어 과제 마감을 확인할 수 없어요.\n\n- {_ADD_ICS}"
            return self._reply(text, "held", [], tools=["campus_life.today"])
        ics_sources = sources[-1:]
        work = [i for i in items if i.kind == "assignment_due"]
        work = [_Item(i.title, i.kind, i.start, i.end, i.all_day, 1) for i in work]  # one source in this reply
        on_day = self._on(day, work)
        when = self._when_word(day, today)
        lines: list[str]
        if on_day:
            open_ = [i for i in on_day if not self._passed(i)]
            urgent = open_[0] if open_ else None
            if urgent:
                head = f"{when} 마감 과제는 {len(on_day)}개이고, 제일 급한 건 **{urgent.title}**({urgent.when()})예요."
            else:
                head = f"{when} 마감 과제 {len(on_day)}개는 모두 마감 시각이 지났어요."
            lines = [head, "", *self._table(on_day)]
            if any(i.all_day for i in on_day):
                lines += [
                    "",
                    "- '시간 정보 없음'은 캘린더에 마감 시각 없이 날짜만 있는 과제예요. 과제 공지에서 시각을 확인해 주세요.",
                ]
            if any(self._passed(i) for i in on_day):
                lines.append("- 마감 시각이 이미 지난 과제는 급한 순서에서 뺐어요.")
            deadline = urgent.end.date().isoformat() if urgent else None
        else:
            end = day + timedelta(days=_UPCOMING_DAYS)
            later = sorted((i for i in work if day < i.end.date() <= end), key=lambda i: i.sort_key)[:_UPCOMING_MAX]
            if not later:
                text = (
                    f"{when} 마감인 과제는 없어요. 앞으로 {_UPCOMING_DAYS}일 안에 마감인 과제도 가져온 캘린더에 없어요."
                )
                return self._reply(text, "answered", ics_sources, tools=["campus_life.today"])
            urgent = later[0]
            due = f"{_label(urgent.end.date())} {urgent.when()}"
            lines = [
                f"{when} 마감인 과제는 없어요. 다음으로 급한 건 **{urgent.title}**({due})예요.",
                "",
                *self._table(later, with_date=True),
            ]
            deadline = urgent.end.date().isoformat()
        lines += ["", '마감을 홈에 고정하거나, 다른 날이 궁금하면 "내일은?"이라고 물어보세요.']
        return self._reply("\n".join(lines), "answered", ics_sources, deadline, tools=["campus_life.today"])
