"""Flow A: timetable design in chat, backed by features/timetable/chat_plan.py (P5 generator + verifier)."""

from __future__ import annotations

from app.features.timetable import chat_plan

from .base import FlowContext, FlowReply


def _names_other_department(user_id: str, text: str) -> bool:
    from .cross_major import _COURSE, _profile_department, _resolve

    try:
        return bool(_COURSE.search(text) and _resolve(text, _profile_department(user_id)).any)
    except Exception:  # noqa: BLE001 - catalog unreadable: keep the planner's behaviour
        return False


def _section_ids(lines) -> list[str]:
    """Catalog section ids of a plan's CourseLines (code + section), so review questions can name them."""
    from app.features.timetable import review_swap

    try:
        index = {(c.code, str(c.section)): c.course_id for c in review_swap.catalog_sections()}
    except Exception:  # noqa: BLE001
        return []
    return [i for ln in lines if (i := index.get((ln.code, str(ln.section))))]


class TimetableFlow:
    name = "timetable"

    def __init__(self, planner: chat_plan.TimetableChatPlanner | None = None):
        self.planner = planner or chat_plan.TimetableChatPlanner()

    def starts(self, text: str) -> bool:
        # an orphan change ("월요일 오전도 빼줘" in a new chat) too: the planner explains nothing carries over
        return bool(chat_plan._START.search(text) or chat_plan._ORPHAN_CHANGE.search(text))

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        if _names_other_department(ctx.user_id, text):
            return None  # "경영학과 수업도 넣어줘": the cross-major flow plans with that department, not the profile's
        reply = self.planner.handle(ctx.user_id, ctx.session_id, text)
        if reply is None:
            return None
        self._share(ctx, reply)
        calls = dict(reply.calls)
        mode = (calls.get("conditions") or {}).get("mode", "")
        calls["llm"] = {"llm": "used", "rule:llm_failed": "failed"}.get(mode, "off" if mode else "none")
        calls["tools"] = ["timetable.generator"] if (calls.get("generator") or {}).get("ran") else []
        text_out = reply.text
        if mode == "rule:llm_failed":
            text_out += (
                "\n(AI 조건 해석 호출이 실패해 이번에는 규칙으로 조건을 읽었어요. 결과는 같은 코드 검증을 거쳤어요.)"
            )
        if reply.plans:  # follow-ups ("그 수업들 시험은?", "과제 덜한 분반으로") refer to the best candidate shown
            ctx.shared["plan"] = {"id": reply.plans[0].timetable_id}
            ctx.shared["candidates"] = _section_ids(reply.plans[0].courses)
            ctx.shared.pop("selected", None)
        return FlowReply(text_out, reply.status, list(reply.sources), None, calls)

    def _share(self, ctx: FlowContext, reply) -> None:
        """Conditions and the shown courses, so another flow ("프랑스어문학과 두 과목 넣어줘") keeps them."""
        if not hasattr(self.planner, "state"):
            return
        st = self.planner.state(ctx.user_id, ctx.session_id)
        before = ctx.shared.get("conditions") or {}
        ctx.shared["conditions"] = {
            "credits": st.max_credits if st.max_credits is not None else st.min_credits,
            "year": st.year,
            "free_days": st.free_days,
            "avoid_slots": st.avoid_slots,
            "codes": tuple((c.code, c.name) for c in reply.plans[0].courses)
            if reply.plans
            else before.get("codes", ()),
        }
