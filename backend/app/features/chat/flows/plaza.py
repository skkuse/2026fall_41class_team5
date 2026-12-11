"""Flow P: 공강 광장 in Ask Campus. Rules only; nobody's timetable leaves the server.

- "오늘 공강에 자과캠에서 할 거 있어?" -> my free gaps today (from my own timetable draft) and the open meetups on that
  campus that fit one of them. No timetable -> say so and link to it; nothing is guessed.
- "소공개 시험 스터디 열고 싶어" -> a DRAFT only: the class is matched in my own timetable (an abbreviation must match
  exactly one class), the time is my next free gap. Nothing is published until the student confirms ("올려줘").
  Edits before that: "6명", "17시", "취소". Existing study groups for the same class are linked.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from app.campus_life import freetime
from app.campus_life.provider import KST

from .base import FlowContext, FlowReply

_FREE_ASK = re.compile(r"공강.{0,20}(할\s*거|할\s*게|뭐\s*하|뭐\s*할|모임|같이|놀|있어|있나)")
_OPEN = re.compile(r"(스터디|밥약|모임).{0,10}(열|만들|모집|올리|하고\s*싶|구하)")
_CONFIRM = re.compile(r"^\s*(응|네|예|좋아|그래|ㅇㅇ|ㅇㅋ|오케이|올려|올려줘|게시|등록|그대로)")
_CANCEL = re.compile(r"취소|안\s*할래|그만|됐어")
_PEOPLE = re.compile(r"(\d{1,2})\s*명")
_HOUR = re.compile(r"(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분|\s*반)?")
_CAMPUS = (
    ("자연과학", ("자과캠", "자연과학", "자연캠", "율전", "수원")),
    ("인문사회", ("인사캠", "인문사회", "인문캠", "명륜", "서울")),
)
_PROFILE_CAMPUS = {"natural": "자연과학", "humanities": "인문사회"}
_PLAZA = "[공강 광장](/plaza)"
_TIMETABLE = "[시간표 담기](/timetable)"


def _campus(text: str) -> str | None:
    return next((name for name, words in _CAMPUS if any(w in text for w in words)), None)


def _is_abbrev(short: str, name: str) -> bool:
    """'소공개' ~ '소프트웨어공학개론': same first letter, every letter in order."""
    short, name = short.replace(" ", ""), name.replace(" ", "")
    if not short or short[0] != name[:1]:
        return False
    i = 0
    for ch in name:
        if i < len(short) and ch == short[i]:
            i += 1
    return i == len(short)


def match_course(text: str, courses: list[dict]) -> list[dict]:
    words = re.findall(r"[가-힣A-Za-z0-9]{2,}", text)
    exact = [c for c in courses if c.get("name") and c["name"].replace(" ", "") in text.replace(" ", "")]
    if exact:
        return exact
    found = []
    for c in courses:
        if any(_is_abbrev(w, c.get("name", "")) for w in words if w not in ("스터디", "시험", "열고", "싶어")):
            found.append(c)
    return found


def _label(minutes: int) -> str:
    return freetime.hhmm(minutes)


class PlazaFlow:
    name = "plaza"

    def __init__(self, social=None, draft=None, campus_of=None):
        self._social = social  # tests inject
        self._draft = draft  # user_id -> list of course dicts
        self._campus_of = campus_of

    def starts(self, text: str) -> bool:
        return bool(_FREE_ASK.search(text) or _OPEN.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        pending = ctx.state.get("draft")
        if not self.starts(text):
            if not (ctx.active and pending):
                return None
            return self._follow_up(ctx, text, pending)
        if _OPEN.search(text):
            return self._draft_reply(ctx, text)
        return self._free_now(ctx, text)

    # -- services -----------------------------------------------------------------------------------------------
    def _svc(self):
        if self._social is not None:
            return self._social
        from app.campus_life.social import social_service

        return social_service

    def _courses(self, user_id: str) -> list[dict]:
        return self._draft(user_id) if self._draft else freetime._draft(user_id)

    def _my_campus(self, user_id: str) -> str | None:
        if self._campus_of:
            return self._campus_of(user_id)
        from app.shared import profile_store

        return _PROFILE_CAMPUS.get(profile_store.campus(user_id) or "")

    @staticmethod
    def _now(ctx: FlowContext) -> int:
        real = datetime.now(KST)
        return real.hour * 60 + real.minute if real.date() == ctx.today else 0

    # -- "오늘 공강에 할 거 있어?" ------------------------------------------------------------------------------------
    def _free_now(self, ctx: FlowContext, text: str) -> FlowReply:
        courses = self._courses(ctx.user_id)
        campus = _campus(text) or self._my_campus(ctx.user_id)
        calls = {"llm": "none", "tools": ["campus_life.freetime", "social.lounge"], "flow": "plaza"}
        if not courses:
            return FlowReply(
                f"내 시간표가 없어서 공강을 계산할 수 없어요. {_TIMETABLE}에서 과목을 담으면 공강에 맞는 모임을 찾아 드려요. "
                f"지금 열린 모임은 {_PLAZA}에서 볼 수 있어요.",
                "answered", [], None, calls,
            )  # fmt: skip
        now = self._now(ctx)
        free = [(max(a, now), b) for a, b in freetime.gaps(freetime.classes_on(ctx.user_id, ctx.today, courses))]
        free = [(a, b) for a, b in free if b - a >= freetime.MIN_GAP]
        lounge = self._svc().lounge(ctx.user_id, None, False, None)
        today = ctx.today.isoformat()
        fits = [
            m for m in lounge["meetups"]
            if m["date"] == today and not m.get("isPast") and m.get("fitsMyFreeTime") and not m.get("isMine")
            and (not campus or m["campus"].startswith(campus))
        ]  # fmt: skip
        where = f"{campus}캠퍼스" if campus else "전체 캠퍼스"
        lines = [f"오늘({ctx.today.month}/{ctx.today.day}) 내 시간표 기준 공강: "
                 + (", ".join(f"{_label(a)}~{_label(b)}" for a, b in free) or "남은 공강이 없어요")]  # fmt: skip
        if fits:
            lines.append(f"\n{where}에서 내 공강에 맞는 모임이에요.")
            for m in fits[:5]:
                end = int(m["time"][:2]) * 60 + int(m["time"][3:5]) + m["durationMinutes"]
                same = " · 같은 수업" if m.get("sameClass") else ""
                left = m["capacity"] - m["acceptedCount"]
                lines.append(
                    f"- **{m['title']}** · {m['time']}~{_label(end)} · {m.get('place') or '장소 미정'} · 남은 자리 {left}{same}"
                )
            lines.append(f"\n신청은 {_PLAZA}에서 할 수 있어요. 모임장이 수락하면 내 일정에 넣을 수 있어요.")
        else:
            lines.append(f"\n{where}에 오늘 내 공강에 맞는 열린 모임은 없어요.")
            lines.append('직접 열어 볼까요? 예: "소공개 시험 스터디 열고 싶어"')
        lines.append("\n공강은 내 시간표로만 계산하고, 다른 사람의 시간표는 보지도 보여 주지도 않아요.")
        return FlowReply("\n".join(lines), "answered", [], None, calls)

    # -- "스터디 열고 싶어" -> draft ---------------------------------------------------------------------------------
    def _slot(self, ctx: FlowContext, courses: list[dict], minutes: int) -> tuple[date, int] | None:
        now = self._now(ctx)
        for offset in range(0, 7):
            day = ctx.today + timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            for a, b in freetime.gaps(freetime.classes_on(ctx.user_id, day, courses)):
                start = max(a, now + 60) if offset == 0 else a
                start = -(-start // 30) * 30  # next half hour
                if start + minutes <= b:
                    return day, start
        return None

    def _draft_reply(self, ctx: FlowContext, text: str) -> FlowReply:
        calls = {"llm": "none", "tools": ["campus_life.freetime"], "flow": "plaza"}
        courses = self._courses(ctx.user_id)
        study = "스터디" in text
        course = None
        if study:
            found = match_course(text, courses)
            if len(found) > 1:
                names = ", ".join(c["name"] for c in found)
                return FlowReply(f"어느 수업인가요? 내 시간표에서 {names}가 해당돼요.", "ask", [], None, calls)
            course = found[0] if found else None
        kind = "study" if study else "meal" if "밥" in text else "hangout"
        topic = "시험 스터디" if "시험" in text else "스터디" if study else "밥약" if kind == "meal" else "모임"
        title = f"{course['name']} {topic}" if course else topic
        slot = self._slot(ctx, courses, 60) if courses else None
        campus = _campus(text) or self._my_campus(ctx.user_id) or "자연과학"
        draft = {
            "title": title[:60], "kind": kind, "campus": campus, "capacity": 4, "durationMinutes": 60,
            "place": "모임에서 정하기", "courseCode": course["code"] if course else None,
            "courseName": course["name"] if course else None,
            "date": (slot[0] if slot else ctx.today + timedelta(days=1)).isoformat(),
            "time": _label(slot[1]) if slot else "18:00", "interestTags": [],
        }  # fmt: skip
        ctx.state["draft"] = draft
        note = "내 공강에 맞춘 시간이에요." if slot else "시간표가 없어 공강을 계산하지 못했어요. 시간을 알려 주세요."
        if study and course is None:
            note += " 내 시간표에서 해당 수업을 찾지 못해 수업 연결 없이 만들었어요."
        return FlowReply(self._show(draft, note, ctx), "ask", [], None, calls)

    def _same_class(self, ctx: FlowContext, draft: dict) -> list[dict]:
        if not draft.get("courseCode"):
            return []
        lounge = self._svc().lounge(ctx.user_id, None, False, None)
        return [m for m in lounge["meetups"] if m.get("courseCode") == draft["courseCode"] and not m.get("isPast")]

    def _show(self, draft: dict, note: str, ctx: FlowContext) -> str:
        d = date.fromisoformat(draft["date"])
        end = int(draft["time"][:2]) * 60 + int(draft["time"][3:5]) + draft["durationMinutes"]
        lines = [
            "**모임 초안** (아직 올리지 않았어요)",
            f"- 제목: {draft['title']}",
            f"- 언제: {d.month}/{d.day}({'월화수목금토일'[d.weekday()]}) {draft['time']}~{_label(end)} · {note}",
            f"- 어디: {draft['campus']}캠퍼스 · {draft['place']}",
            f"- 인원: {draft['capacity']}명",
        ]
        if draft.get("courseName"):
            lines.append(f"- 수업: {draft['courseName']} (같은 수업 듣는 학생에게 '같은 수업'으로 보여요)")
        same = self._same_class(ctx, draft)
        if same:
            lines.append(f"\n같은 수업 스터디가 이미 {len(same)}개 있어요. 새로 열기 전에 {_PLAZA}에서 확인해 보세요.")
            lines += [f"- {m['title']} · {m['date'][5:]} {m['time']}" for m in same[:3]]
        lines.append('\n"올려줘"라고 하면 공강 광장에 올려요. "6명", "17시"처럼 바꾸거나 "취소"할 수 있어요.')
        return "\n".join(lines)

    def _follow_up(self, ctx: FlowContext, text: str, draft: dict) -> FlowReply | None:
        calls = {"llm": "none", "tools": ["social.meetups"], "flow": "plaza"}
        if _CANCEL.search(text):
            ctx.state.pop("draft", None)
            return FlowReply("초안을 지웠어요. 아무것도 올리지 않았어요.", "answered", [], None, calls)
        changed = False
        if m := _PEOPLE.search(text):
            draft["capacity"] = max(2, min(30, int(m.group(1))))
            changed = True
        if m := _HOUR.search(text):
            hour = int(m.group(2)) + (12 if m.group(1) == "오후" and int(m.group(2)) < 12 else 0)
            hour += 12 if not m.group(1) and 1 <= hour <= 8 else 0
            minute = 30 if "반" in m.group(0) else int(m.group(3) or 0)
            draft["time"] = f"{hour:02d}:{minute:02d}"
            changed = True
        if changed:
            ctx.state["draft"] = draft
            return FlowReply(self._show(draft, "요청하신 대로 바꿨어요.", ctx), "ask", [], None, calls)
        if _CONFIRM.search(text):
            made = self._svc().create_meetup(ctx.user_id, dict(draft))
            ctx.state.pop("draft", None)
            calls["meetup"] = "created"
            return FlowReply(
                f"공강 광장에 올렸어요: **{made['title']}** · {made['date'][5:]} {made['time']}. "
                f"신청이 오면 {_PLAZA}의 '내가 연 모임'에서 수락할 수 있어요. 수락하면 참여자도 일정에 넣을 수 있어요.",
                "answered", [], None, calls,
            )  # fmt: skip
        return None
