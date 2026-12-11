"""Timetable agent: course questions over the catalog and review statistics (FR-AGT-01).

Course facts come only from the catalog; difficulty and workload only from review statistics with enough samples.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from app.contracts import chat as C

from ..core.verifier import SourceText
from ..tools.catalog import CatalogTool, catalog_path
from ..tools.reviews import ReviewStatsTool
from .common import Turn

# Difficulty and workload are answered only from review statistics with enough samples.
_EASY = ("쉬운", "가벼운", "워크로드", "부담 적", "어려", "난이도", "빡세", "꿀강", "후기")
_COURSE_WORDS = ("수업", "강의", "과목")
_CODE = re.compile(r"\b[A-Za-z]{2,}\d{3,}\b")
_NO_MATCH = "카탈로그에서 질문과 일치하는 강의를 찾지 못했어요. 과목명을 확인해 주세요."
_INSUFFICIENT = "후기 표본이 적어 난이도·workload를 판단할 수 없어요 (insufficient data) [1]."


def credit_lines(courses: list[dict[str, object]]) -> str:
    """The catalog's credit field written as "N학점", so the Verifier finds the number the answer gives."""
    return "\n".join(f"{c['name']} {c['credit']}학점" for c in courses[:5] if c.get("credit") is not None)


def course_text(courses: list[dict[str, object]], credits: bool = False) -> str:
    rows = []
    for course in courses[:5]:
        times = course.get("times") or []
        schedule = ", ".join(f"{day} {start}~{end}" for day, start, end in times)
        if not schedule and course.get("day"):
            schedule = f"{course['day']} {course.get('start_time') or '시간 미상'}"
        credit = f", {course['credit']}학점" if credits and course.get("credit") is not None else ""
        rows.append(
            f"{course['name']} ({course['code']}-{course.get('section') or '분반 미상'}) "
            f"교수 {course.get('professor') or '미지정'}, {schedule or '시간 미상'}{credit}"
        )
    return "조건에 맞는 강의: " + "; ".join(rows) + " [1]."


def named_course_rows(question: str, rows: list[dict[str, object]]) -> list[dict[str, object]] | None:
    """Apply exact normalized-name matching when a professor asks for a named course."""
    if "교수" not in question or _CODE.search(question):  # a course code already names the course
        return None
    compact_question = CatalogTool._normalize(question)
    contained = [row for row in rows if CatalogTool._normalize(str(row.get("name", ""))) in compact_question]
    if contained:
        # Prefer the longest name when a short course name is a substring of a more specific named course.
        longest = max(len(CatalogTool._normalize(str(row.get("name", "")))) for row in contained)
        return [row for row in contained if len(CatalogTool._normalize(str(row.get("name", "")))) == longest]
    match = re.search(r"(.+?)\s*교수(?:님)?", question)
    if not match:
        return None
    requested = CatalogTool._normalize(match.group(1))
    for word in _COURSE_WORDS:  # "자료구조 수업 교수님" names 자료구조, not a course called "자료구조수업"
        requested = requested.replace(word, "")
    # A short prefix is a professor name (e.g. 김교수), not a course name.
    if len(requested) <= 3:
        return None
    exact = [row for row in rows if CatalogTool._normalize(str(row.get("name", ""))) == requested]
    return exact or [row for row in rows if requested in CatalogTool._normalize(str(row.get("name", "")))]


class TimetableAgent:
    name = "timetable"

    async def run(self, turn: Turn) -> AsyncIterator[C.ChatEvent]:
        question = turn.question
        try:
            result = await turn.registry.acall("course_search", question)
        except Exception:
            result = []
        if result:
            named = named_course_rows(question, result)
            if named is not None:
                result = named
        if not result:
            for event in turn.held(_NO_MATCH):
                yield event
            return
        source_id = CatalogTool.source if catalog_path() else "catalog:synthetic-demo"
        review_source: str | None = None
        if any(word in question for word in _EASY):
            stats = [
                s for s in ReviewStatsTool().for_courses(result) if not s["low_sample"] and int(s["review_count"]) >= 5
            ]
            if stats:
                stats.sort(key=lambda s: (-float(s["rating"] or 0), int(s["review_count"])))
                result = [s["course"] for s in stats]
                review_source = ReviewStatsTool().source(int(stats[0]["review_count"]))
            else:
                review_source = "insufficient data"
        title = "Course catalog" if source_id == CatalogTool.source else "Course catalog (Synthetic/Demo)"
        credits = "학점" in question
        source_text = f"{result}\n{credit_lines(result)}" if credits else str(result)
        source = SourceText(1, source_text, True, title, source_id)
        turn.trace.add("source", source_id=source_id)
        extra: list[C.Source] = []
        if review_source and review_source.startswith("reviews:"):
            turn.trace.add("source", source_id=review_source)
            extra.append(C.Source(title="Review statistics", url=review_source))
        text = _INSUFFICIENT if review_source == "insufficient data" else course_text(result, credits)
        events = turn.answer(source, text, extra)
        if events is None:
            if review_source == "insufficient data":
                turn.finish("passed")
                events = [
                    C.DeltaEvent(text=_INSUFFICIENT),
                    C.DoneEvent(chatId=turn.chat_id, status="answered", sources=[C.Source(title=title, url=source_id)]),
                ]
            else:
                events = turn.held(
                    "카탈로그가 로드되지 않아 데모 데이터로 확인할 수 없어요 [1].",
                    sources=[C.Source(title="Catalog demo", url="catalog:everytime_2026-2")],
                )
        for event in events:
            yield event
