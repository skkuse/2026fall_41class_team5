"""Flow A: "지금 지원 가능한 학부생 AI 대외활동 있어?" -> verified open opportunities that fit an undergraduate.

Only `campus_life.notices.verified` (official site, closing date confirmed on the source page, not closed). A notice is
"지원 가능" only then. Graduate-only, hiring, staff and company notices are dropped. A topic word (AI, 데이터, 창업...)
is matched in the title only; when nothing matches, the reply says so and lists the other open student notices as
not topic-specific. The target is the one written in the title, else "원문에서 확인". No LLM; nothing is invented.
"""

from __future__ import annotations

import re
from datetime import datetime

from app.campus_life.provider import KST

from .base import FlowContext, FlowReply
from .week import _GRADUATE_ONLY, _NOT_STUDENTS, closing_text, target_text

_START = re.compile(r"대외\s*활동|공모전|서포터즈|경진\s*대회|해커톤|(?:참가자|참여자)\s*모집|활동.{0,8}(?:지원|모집)")
_NOT_MINE = re.compile(r"동아리|소모임|장학|수강\s*신청|시간표")
# topic -> words that must appear in the notice title
TOPICS: dict[str, tuple[str, ...]] = {
    "AI": ("AI", "인공지능", "머신러닝", "딥러닝", "LLM", "생성형"),
    "데이터": ("데이터", "빅데이터"),
    "SW·IT": ("SW", "소프트웨어", "IT", "코딩", "프로그래밍", "개발"),
    "창업": ("창업", "스타트업"),
    "봉사": ("봉사",),
    "글로벌": ("해외", "글로벌", "교환", "국제"),
}
_ASK = {
    "AI": re.compile(r"\bAI\b|에이아이|인공\s*지능|머신\s*러닝|딥\s*러닝|LLM|생성형", re.I),
    "데이터": re.compile(r"데이터"),
    "SW·IT": re.compile(r"\bSW\b|\bIT\b|소프트웨어|코딩|프로그래밍|개발", re.I),
    "창업": re.compile(r"창업|스타트업"),
    "봉사": re.compile(r"봉사"),
    "글로벌": re.compile(r"해외|글로벌|교환|국제"),
}
_ACTIVITY = re.compile(r"모집|참가|참여|공모|대회|서포터즈|프로그램|캠프|학교|해커톤")
_MAX = 5


def topics_in(text: str) -> list[str]:
    return [name for name, rx in _ASK.items() if rx.search(text)]


def _hits(title: str, topic: str) -> bool:
    words = TOPICS[topic]
    return any(re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", title) for w in words)


class ActivityFlow:
    name = "activity"

    def __init__(self, notices=None):
        self._notices = notices  # (now) -> {"opportunities": [...], "school": [...]}; tests inject

    def starts(self, text: str) -> bool:
        return bool(_START.search(text) and not _NOT_MINE.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        if not self.starts(text):
            return None
        now = datetime.combine(ctx.today, datetime.now(KST).time(), KST)
        rows = self._open(now)
        wanted = topics_in(text)
        label = "·".join(wanted)
        match = [n for n in rows if not wanted or any(_hits(n["title"], t) for t in wanted)]
        rest = [n for n in rows if n not in match]
        sources: list[tuple[str, str]] = []

        def card(n: dict, reason: str) -> str:
            sources.append((n["title"], n["url"]))
            return (
                f"- **{n['title']}** — 마감 {closing_text(n['closes'], n['title'])} · 대상: {target_text(n['title'])}"
                f" · 이유: {reason} [{len(sources)}]"
            )

        today = f"{ctx.today.month}월 {ctx.today.day}일"
        lines: list[str] = []
        if match:
            lines.append(f"{today} 기준, 마감일이 확인된 {label + ' ' if label else ''}활동 모집이에요.")
            lines += [card(n, f"제목에 '{label}' 관련 단어" if label else "학생 대상 모집") for n in match[:_MAX]]
        elif wanted:
            lines.append(
                f"{today} 기준, 학교 공식 공지 중 마감일이 확인된 **{label} 관련 활동 모집은 없어요**. "
                "없는 공고를 만들어 드리지는 않아요."
            )
            if rest:
                lines += ["", f"지금 지원할 수 있는 다른 학생 대상 모집이에요 ({label} 전용은 아니에요)."]
                lines += [card(n, f"{label} 전용은 아니지만 지금 마감 전") for n in rest[:_MAX]]
        else:
            lines.append(f"{today} 기준, 마감일이 확인된 학생 대상 모집이 없어요.")
        lines += [
            "",
            "대상은 공고 제목에 적힌 대로이고, 적혀 있지 않으면 '원문에서 확인'이에요. 자격 조건은 원문을 꼭 확인해 주세요. "
            "학교 공식 홈페이지에서 마감일을 확인한 공고만 보여요. 대학원생·채용·기업 대상 공고는 뺐어요.",
        ]
        first = (match or rest or [None])[0]
        return FlowReply(
            "\n".join(lines),
            "answered",
            sources,
            first["closes"].date().isoformat() if first else None,
            {"llm": "none", "tools": ["notices.verified"], "flow": "activity", "topics": wanted},
        )

    def _open(self, now: datetime) -> list[dict]:
        if self._notices is not None:
            found = self._notices(now)
        else:
            from app.campus_life.notices import verified

            try:
                found = verified([], now)
            except Exception:  # noqa: BLE001 - notices DB missing: say nothing is confirmed
                found = {"opportunities": [], "school": []}
        rows = []
        for n in [*found.get("opportunities", []), *found.get("school", [])]:
            title = n["title"]
            if n.get("category") == "scholarship" or _GRADUATE_ONLY.search(title) or _NOT_STUDENTS.search(title):
                continue
            if n.get("category") != "opportunity" and not _ACTIVITY.search(title):
                continue
            if "학과진입" in title:
                continue
            rows.append({**n, "closes": datetime.fromisoformat(n["deadline"]).astimezone(KST)})
        return sorted(rows, key=lambda n: n["closes"])
