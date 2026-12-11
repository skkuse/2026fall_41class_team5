"""CourseAgent (SDD Agent Core): answers a timetable question with four whitelisted tools.

    syllabus_search     courses close to the interest (embeddings, keyword topics as fallback)
    graduation_checker  remaining credits per category + required courses not yet taken
    timetable_solver    the real TimetableService.generate (code-decided plans, CON-005)
    review_summary      verified review summary for a lecture (AI summary if present, else rule-based)

It reuses P1's agent core instead of re-implementing it: ToolRegistry (whitelist, per-tool limit, turn budget),
Trace/TraceBuffer (CP_AGENT_TRACE=1) and the citation Verifier. Every answer line cites the tool output it was
built from; lines the Verifier rejects are dropped. The LLM is used only to read the question
(llm_conditions.interpret), never to state facts, so the agent also works fully offline.

Orchestrator hook-up is P1's: for intent "timetable", call `CourseAgent().handle(user_id, question)`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agent.core.tools import BudgetExceeded, ToolLimitError, ToolRegistry
from app.agent.core.trace import TRACE_BUFFER, Trace, TraceBuffer
from app.agent.core.verifier import SourceText, Verifier
from app.contracts import timetable as T
from app.errors import ApiError
from app.features.reviews import service as reviews

from . import semantic
from . import service as svc
from .graduation import completed_totals, course_label, missing_choices, missing_required, synthetic_rule
from .llm_conditions import interpret

TOOLS = frozenset({"syllabus_search", "graduation_checker", "timetable_solver", "review_summary"})
MAX_REVIEWS = 3  # == ToolRegistry per-tool limit
SEARCH_LIMIT = 5


@dataclass
class CourseAnswer:
    lines: list[dict[str, object]]  # {"text": ..., "citations": [...]}, renumbered by the Verifier
    response: T.TimetableResponse | None
    tools: list[str] = field(default_factory=list)
    used_llm: bool = False
    verifier: str = "ok"

    @property
    def text(self) -> str:
        return "\n".join(str(line["text"]) for line in self.lines)


class CourseAgent:
    name = "course"

    def __init__(self, service: svc.Service | None = None, trace_buffer: TraceBuffer | None = None):
        self.service = service or svc.Service()
        self.trace_buffer = trace_buffer or TRACE_BUFFER

    # --- tools -------------------------------------------------------------------------------------
    def _department(self, user_id: str) -> str:
        return svc._profile(user_id).get("department") or "소프트웨어학과"

    def syllabus_search(self, *, user_id: str, query: str, interests: tuple[str, ...], semester: str) -> list[dict]:
        courses, _source, _notes = self.service._pool(self._department(user_id), semester)
        close = semantic.match(courses, query) if query.strip() else {}
        if close:
            hits = sorted((c for c in courses if c.course_id in close), key=lambda c: -close[c.course_id])
            how = "embedding"
        else:
            hits = [c for c in courses if set(c.topics) & set(interests)]
            how = "keyword"
        seen: set[str] = set()
        rows = []
        for c in hits:
            if c.code not in seen:
                seen.add(c.code)
                rows.append({"code": c.code, "name": c.name, "credits": c.credits, "match": how})
        return rows[:SEARCH_LIMIT]

    def graduation_checker(self, *, user_id: str, semester: str) -> dict:
        profile = svc._profile(user_id)
        _courses, source, _notes = self.service._pool(self._department(user_id), semester)
        if source == svc.catalog_source.SYNTHETIC_SOURCE:
            rule = synthetic_rule()
        else:
            rule = svc.student_rule(user_id, self._department(user_id), profile.get("admissionYear"))
        if rule is None:
            return {"label": None, "remaining": {}, "missingRequired": [], "missingChoices": []}
        rows = svc._completed(user_id)
        totals = completed_totals(rule, rows)
        remaining = {k: v - totals.get(k, 0.0) for k, v in rule.category_credits.items() if v - totals.get(k, 0.0) > 0}
        codes = {r["courseCode"] for r in rows}
        return {
            "label": rule.label,
            "remaining": remaining,
            "missingRequired": [course_label(rule, c) for c in missing_required(rule, codes)],
            "missingChoices": [c.label for c in missing_choices(rule, codes)],
        }

    def timetable_solver(self, *, user_id: str, request: T.TimetableRequest) -> T.TimetableResponse:
        return self.service.generate(user_id, request)

    @staticmethod
    def review_summary(*, lecture_id: str | None) -> T.ReviewSummary | None:
        return reviews.summarize(lecture_id)

    # --- turn --------------------------------------------------------------------------------------
    def _registry(self, trace: Trace, called: list[str]) -> ToolRegistry:
        def on_call(name: str, keys: tuple[str, ...]) -> None:
            called.append(name)
            trace.add("tool", tool=name, args=dict.fromkeys(keys, True))

        registry = ToolRegistry(
            per_tool_limit=MAX_REVIEWS, turn_budget_seconds=30.0, allowed_tools=TOOLS, on_call=on_call
        )
        registry.register("syllabus_search", self.syllabus_search)
        registry.register("graduation_checker", self.graduation_checker)
        registry.register("timetable_solver", self.timetable_solver)
        registry.register("review_summary", self.review_summary)
        return registry

    def handle(self, user_id: str, question: str, semester: str = svc.SEMESTER) -> CourseAnswer:
        trace = self.trace_buffer.start(question, user_id)
        called: list[str] = []
        registry = self._registry(trace, called)
        reading = interpret(question)
        trace.add("parse", used_llm=reading.used_llm)
        sources: list[SourceText] = []
        lines: list[dict[str, object]] = []

        def cite(text: str, line: str | None = None) -> None:
            sources.append(SourceText(id=len(sources) + 1, text=text))
            lines.append({"text": f"{line or text} [{len(sources)}]", "citations": [len(sources)]})

        response: T.TimetableResponse | None = None
        try:
            grad = registry.call("graduation_checker", user_id=user_id, semester=semester)
            if grad["remaining"]:
                parts = ", ".join(f"{k} {v:g}학점" for k, v in list(grad["remaining"].items())[:4])
                cite(f"남은 졸업요건({grad['label']}): {parts}")
            if grad["missingRequired"]:
                cite("아직 듣지 않은 필수과목: " + ", ".join(grad["missingRequired"]))
            if grad["missingChoices"]:
                cite("골라서 들어야 하는데 아직 못 채운 것: " + ", ".join(grad["missingChoices"]))
            query = reading.interest_query or ("" if reading.used_llm else question)
            hits = registry.call(
                "syllabus_search",
                user_id=user_id,
                query=query,
                interests=tuple(reading.conditions.interests),
                semester=semester,
            )
            if hits:
                cite("관심 분야와 가까운 과목: " + ", ".join(f"{h['name']}({h['code']})" for h in hits))
            request = T.TimetableRequest(semester=semester, request=question[:500])
            response = registry.call("timetable_solver", user_id=user_id, request=request)
            if response.status == "ok" and response.plans:
                plan = response.plans[0]
                names = ", ".join(c.courseName for c in plan.courses)
                pool, _, _ = self.service._pool(self._department(user_id), semester)
                lecture_ids = {c.course_id: c.lecture_id for c in pool}
                cite(f"1안 {plan.totalCredits:g}학점: {names}", f"추천 1안은 {plan.totalCredits:g}학점이에요: {names}")
                for course in plan.courses:
                    if called.count("review_summary") >= MAX_REVIEWS:
                        break
                    summary = registry.call("review_summary", lecture_id=lecture_ids.get(course.courseId))
                    if summary is not None and summary.reviewCount >= reviews.MIN_REVIEWS:
                        cite(f"{course.courseName} 강의평: {summary.summary}")
            elif response.failure is not None:
                for conflict in response.failure.conflicts[:2]:
                    cite(conflict.detail)
                for suggestion in response.failure.suggestions[:2]:
                    cite(suggestion.text)
        except ApiError as exc:
            lines.append({"text": exc.message, "citations": []})
        except (ToolLimitError, BudgetExceeded):
            lines.append({"text": "시간이 너무 오래 걸려서 여기까지만 답할게요.", "citations": []})
        result = Verifier(sources).verify(lines)
        bad = {e.line for e in result.errors}
        kept = [{"text": v.text, "citations": list(v.citations)} for i, v in enumerate(result.lines, 1) if i not in bad]
        verdict = "ok" if result.ok else "dropped:" + ",".join(sorted({e.code for e in result.errors}))
        self.trace_buffer.finish(trace, verdict)
        return CourseAnswer(kept, response, called, reading.used_llm, verdict)
