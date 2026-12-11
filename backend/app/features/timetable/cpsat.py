"""OR-Tools CP-SAT timetable model (SDD 5.2.5). Optional: without `ortools` installed, `available()` is False and
solver.solve() keeps the depth-first search. Rules stay code (CON-005); the model only states them.

Model
  x[i]           1 if candidate section i is taken
  per course     sum x[sections of one course code] <= 1
  per time cell  sum x[sections meeting on (day, period)] <= 1      (periods are disjoint, so this is exact)
  credits        min <= sum credits*x <= max
  objective      max  100*sum(score*x) - 300*campus_days(if commuter) - 5*|credits - target|
  3 plans        each next plan differs from every earlier one by >= 2 course codes (symmetric difference)

One worker + fixed seed keeps results deterministic for tests and demos.
"""

from __future__ import annotations

from collections import defaultdict

from .models import Course, SolverPlan, SolverRequest
from .slots import blocks

try:  # pragma: no cover - import guard exercised by environment, not by tests
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover
    cp_model = None

SCALE = 10  # credits may be 1.5 etc.; CP-SAT needs integers
MAX_PLANS = 3


def available() -> bool:
    return cp_model is not None


def solve(pool: list[Course], request: SolverRequest, target: float, score, budget_s: float) -> list[SolverPlan] | None:
    """Up to 3 plans, [] if the model is infeasible, None if CP-SAT could not decide (caller falls back)."""
    if cp_model is None:
        return None
    model = cp_model.CpModel()
    x = [model.NewBoolVar(f"x{i}") for i in range(len(pool))]
    by_code: dict[str, list[int]] = defaultdict(list)
    by_cell: dict[tuple[str, int], list[int]] = defaultdict(list)
    by_day: dict[str, list[int]] = defaultdict(list)
    starts: dict[str, set[int]] = {}
    spans: list[tuple[int, str, int, int]] = []
    for i, course in enumerate(pool):
        by_code[course.code].append(i)
        for day, start, end in blocks(course):
            by_day[day].append(i)
            starts.setdefault(day, set()).add(start)
            spans.append((i, day, start, end))
    # Interval graphs: every set of mutually overlapping blocks shares some block's start minute, so
    # "<= 1 active section at each start minute" forbids exactly the real (minute-level) overlaps.
    for day, points in starts.items():
        for t in points:
            active = sorted({i for i, d, s, e in spans if d == day and s <= t < e})
            if len(active) > 1:
                by_cell[(day, t)] = active
    for members in (*by_code.values(), *by_cell.values()):
        if len(members) > 1:
            model.Add(sum(x[i] for i in members) <= 1)
    from .solver import ge_area  # local: solver imports this module

    areas: dict[str, list[int]] = defaultdict(list)
    for i, course in enumerate(pool):
        area = ge_area(course, request)
        if area is not None:
            areas[area].append(i)
    for members in areas.values():
        model.Add(sum(x[i] for i in members) <= 1)
    for code in request.required_codes:  # the caller checked that each has an eligible section
        model.Add(sum(x[i] for i in by_code.get(code, [])) == 1)
    credits = sum(round(c.credits * SCALE) * x[i] for i, c in enumerate(pool))
    model.Add(credits >= round(request.min_credits * SCALE))
    model.Add(credits <= round(request.max_credits * SCALE))
    deviation = model.NewIntVar(0, 24 * SCALE, "deviation")
    model.Add(deviation >= credits - round(target * SCALE))
    model.Add(deviation >= round(target * SCALE) - credits)
    objective = sum(100 * score(c) * x[i] for i, c in enumerate(pool)) - 5 * deviation
    if request.commute:
        for day, members in by_day.items():
            used = model.NewBoolVar(f"day_{day}")
            for i in members:
                model.AddImplication(x[i], used)
            objective -= 300 * used
    model.Maximize(objective)
    code_taken = {code: sum(x[i] for i in members) for code, members in by_code.items()}

    plans: list[SolverPlan] = []
    per_plan = max(0.2, budget_s / MAX_PLANS)
    for _ in range(MAX_PLANS):
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = per_plan
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = 7
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if status == cp_model.INFEASIBLE:
                break
            return plans or None  # timeout without any answer: let the caller use DFS
        chosen = tuple(c for i, c in enumerate(pool) if solver.Value(x[i]))
        plans.append(SolverPlan(chosen, sum(c.credits for c in chosen)))
        codes = {c.code for c in chosen}
        # |P \ S| + |S \ P| >= 2  <=>  sum_{c in P} y_c - sum_{c not in P} y_c <= |P| - 2
        model.Add(
            sum(code_taken[c] for c in codes) - sum(v for c, v in code_taken.items() if c not in codes)
            <= len(codes) - 2
        )
    return plans
