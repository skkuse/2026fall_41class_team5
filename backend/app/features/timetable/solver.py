"""Deterministic rule-based timetable search (CON-005: rules are code, not LLM).

Engine: OR-Tools CP-SAT (cpsat.py, SDD 5.2.5) when `ortools` is installed, otherwise -- or with CP_SOLVER=dfs,
or when CP-SAT cannot decide within the budget -- the depth-first search below. Both share the candidate
filter, the scores and the final ranking, so they agree on what a good plan is.

Depth-first search over candidate sections ordered by priority (interests, still-needed graduation
categories, major first). Minute-level overlap check, at most one section per course code, credit
bounds, <= 3 plans that differ by >= 2 courses, hard node/time budget.
"""

import os
import time
from dataclasses import replace

from . import cpsat, review_prefs
from .models import Course, Infeasible, SolverPlan, SolverRequest, Suggestion
from .ranking import relevance
from .slots import blocks, interval, overlaps_lunch

NODE_BUDGET = 400_000
TIME_BUDGET_S = 8.0


def use_cpsat() -> bool:
    return cpsat.available() and os.getenv("CP_SOLVER", "").lower() != "dfs"


def _minutes(course: Course) -> list[tuple[str, int, int]]:
    return blocks(course)


def _overlap(a: list[tuple[str, int, int]], b: list[tuple[str, int, int]]) -> bool:
    return any(x[0] == y[0] and max(x[1], y[1]) < min(x[2], y[2]) for x in a for y in b)


def _conflicts(a: Course, b: Course) -> bool:
    return _overlap(_minutes(a), _minutes(b))


def _blocked(course: Course, request: SolverRequest) -> bool:
    if any(day in request.free_days for day, _, _ in blocks(course)):
        return True
    for day, lo, hi in blocks(course):
        if request.keep_lunch and overlaps_lunch(lo, hi):
            return True
        if any(day == ad and max(lo, interval(astart, aend)[0]) < min(hi, interval(astart, aend)[1])
               for ad, astart, aend in request.avoid_slots):  # fmt: skip
            return True
    return False


_TIER_GAP = 12  # ranking.relevance: department (home) sections score 20, general education 8


def ge_area(course: Course, request: SolverRequest) -> str | None:
    """'교양 위주': one course per general-education area, so a plan is not three 글쓰기 or four 1-credit labs."""
    if not request.prefer_general or not (course.tier == "ge" or "교양" in course.category):
        return None
    return course.category


def _score(course: Course, request: SolverRequest) -> int:
    score = relevance(course, request.interests)
    score += 4 if course.category in request.needed_categories else 0
    score += 6 if course.code in request.preferred_codes else 0
    score += review_prefs.fit(course, request.review_prefs)
    if request.prefer_general:
        # Scored per credit (the plan's credits are fixed, so per-course points would favour many 1-credit labs),
        # with the department-tier relevance gap (home 20 vs ge 8) removed from major sections and +3 per credit
        # for general education. Required courses are a hard constraint, not a score.
        general = course.tier == "ge" or "교양" in course.category
        per_credit = score / 3 + 3 if general else (score - _TIER_GAP) / 3
        return round(course.credits * per_credit)
    return score + (2 if course.category.startswith("전공") else 0)


def _days(plan: SolverPlan) -> int:
    return len({day for c in plan.courses for day, _, _ in c.schedule})


def _search(pool: list[Course], target: float, request: SolverRequest, budget_s: float) -> list[SolverPlan]:
    minutes = {c.course_id: _minutes(c) for c in pool}
    suffix = [0.0] * (len(pool) + 1)
    for i in range(len(pool) - 1, -1, -1):
        suffix[i] = suffix[i + 1] + pool[i].credits
    found: list[SolverPlan] = []
    nodes = [0]
    deadline = time.monotonic() + budget_s

    def accept(chosen: list[Course], credits: float) -> bool:
        codes = {c.code for c in chosen}
        if not request.required_codes <= codes:
            return False
        if any(len(codes ^ {c.code for c in p.courses}) < 2 for p in found):
            return False
        found.append(SolverPlan(tuple(chosen), credits))
        return len(found) >= 3

    def dfs(i: int, chosen: list[Course], busy: list, codes: set[str], credits: float) -> bool:
        if credits >= target and chosen and accept(chosen, credits):
            return True
        if credits >= target:
            return False
        nodes[0] += 1
        if nodes[0] > NODE_BUDGET or time.monotonic() > deadline:
            return True
        for j in range(i, len(pool)):
            if credits + suffix[j] < target:
                return False
            course = pool[j]
            if course.code in codes or credits + course.credits > request.max_credits:
                continue
            area = ge_area(course, request)
            if area is not None and any(ge_area(c, request) == area for c in chosen):
                continue
            blocks = minutes[course.course_id]
            if _overlap(blocks, busy):
                continue
            chosen.append(course)
            if dfs(j + 1, chosen, busy + blocks, codes | {course.code}, credits + course.credits):
                return True
            chosen.pop()
        return False

    dfs(0, [], [], set(), 0.0)
    return found


def _check_required(courses: list[Course], eligible: list[Course], request: SolverRequest) -> None:
    """A required course with no usable section cannot be planned: say which course and why."""
    conflicts = []
    for code in sorted(request.required_codes):
        sections = [c for c in courses if c.code == code]
        if not sections:
            conflicts.append(f"required course {code}: not offered in this catalog")
        elif code in request.completed_codes:
            conflicts.append(f"required course {code}: already completed")
        elif not any(c.code == code for c in eligible):
            order = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
            days = sorted(
                {d for c in sections for d, _, _ in blocks(c)}, key=lambda d: order.index(d) if d in order else 9
            )
            prereq = any(not all(p in request.completed_codes for p in c.prerequisites) for c in sections)
            why = "prerequisites missing" if prereq else "every section falls on freeDays/avoidSlots"
            conflicts.append(f"required course {code}: {why} (sections on {','.join(days)})")
    if conflicts:
        raise Infeasible(conflicts, [Suggestion("필수 과목 조건이나 비울 요일·시간을 바꿔 다시 시도해 보세요", {})])


def solve(courses: list[Course], request: SolverRequest, budget_s: float = TIME_BUDGET_S) -> list[SolverPlan]:
    eligible = [
        c
        for c in courses
        if c.code not in request.completed_codes
        and c.credits > 0
        and not _blocked(c, request)
        and all(p in request.completed_codes for p in c.prerequisites)
    ]
    _check_required(courses, eligible, request)
    # required sections first, so the depth-first search tries them before anything else
    eligible.sort(
        key=lambda c: (c.code not in request.required_codes, -_score(c, request), c.code, c.section, c.course_id)
    )
    target = max(request.min_credits, min(request.max_credits, 15))
    plans = None
    if eligible and use_cpsat():
        found = cpsat.solve(eligible, request, target, lambda c: _score(c, request), budget_s)
        plans = None if found is None else [replace(p, engine="cp-sat") for p in found]
    if plans is None:
        plans = _search(eligible, target, request, budget_s) if eligible else []
        if not plans and target > request.min_credits:
            plans = _search(eligible, request.min_credits, request, budget_s)
    plans = [p for p in plans if request.min_credits <= p.total_credits <= request.max_credits]
    commute_weight = 3 if request.commute else 0  # each extra campus day costs a commuter 3 points
    plans.sort(
        key=lambda p: (
            -(sum(_score(c, request) for c in p.courses) - commute_weight * _days(p)),
            -p.total_credits,
            tuple(c.code for c in p.courses),
        )
    )
    if plans:
        return plans[:3]
    conflicts = []
    if not eligible:
        conflicts.append("freeDays/avoidSlots/prerequisites exclude every available course")
    elif request.min_credits > sum(c.credits for c in eligible):
        conflicts.append("minCredits exceeds available non-conflicting credits")
    else:
        conflicts.append("course schedules overlap or exceed maxCredits")
    change = (
        {"minCredits": max(0, request.min_credits - 3)}
        if request.min_credits
        else {"freeDays": list(request.free_days[:-1])}
    )
    raise Infeasible(conflicts, [Suggestion("조건을 조금 완화해 다시 시도해 보세요", change)])
