"""Find which condition makes a request infeasible (FR-F5-07, SDD 5.2.5).

Re-solve with one condition removed or loosened at a time; every variant that yields a timetable becomes a
concrete conflict + suggestion ("금요일 공강을 지키면 18학점을 채울 수 없어요. 15학점으로 줄여볼까요?").
Each re-solve has a short budget so the whole explanation stays inside the request timeout.
"""

from dataclasses import replace

from .models import Course, Infeasible, SolverRequest, Suggestion
from .solver import solve

_DAY = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금"}
BUDGET_S = 1.0


def _feasible(courses: list[Course], request: SolverRequest) -> bool:
    try:
        return bool(solve(courses, request, budget_s=BUDGET_S))
    except Infeasible:
        return False


def _eul(word: str) -> str:
    """을/를 by the last syllable's final consonant."""
    ch = word[-1]
    has_final = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    return word + ("을" if has_final else "를")


def _fmt(credits: float) -> str:
    return f"{credits:g}"


def explain(courses: list[Course], request: SolverRequest) -> tuple[list[tuple[list[str], str]], list[Suggestion]]:
    """(conflicts [(condition names, detail)], suggestions). Empty when nothing single fixes it."""
    conflicts: list[tuple[list[str], str]] = []
    suggestions: list[Suggestion] = []
    keep = []
    if request.free_days:
        keep.append(f"{', '.join(_DAY[d] for d in request.free_days)}요일 공강")
    if request.avoid_slots:
        keep.append("피할 시간")
    if request.keep_lunch:
        keep.append("점심시간 확보")
    kept = _eul(" · ".join(keep)) if keep else "지금 조건으로는"

    for step in (3, 6, 9):
        lower = request.min_credits - step
        if lower <= 0:
            break
        if _feasible(courses, replace(request, min_credits=lower)):
            conflicts.append(
                (["minCredits", *(["freeDays"] if request.free_days else [])],
                 f"{kept}{' 지키면' if keep else ''} {_fmt(request.min_credits)}학점을 채울 수 없어요.")
            )  # fmt: skip
            suggestions.append(Suggestion(f"{_fmt(lower)}학점으로 줄여볼까요?", {"minCredits": lower}))
            break
    variants = [
        ("freeDays", request.free_days, {"free_days": ()}, {"freeDays": []}, "공강 요일을 빼고 만들어 볼까요?"),
        ("avoidSlots", request.avoid_slots, {"avoid_slots": ()}, {"avoidSlots": []}, "피할 시간을 비우고 만들어 볼까요?"),
        ("keepLunch", request.keep_lunch, {"keep_lunch": False}, {"keepLunch": False}, "점심시간 확보를 끄고 만들어 볼까요?"),
    ]  # fmt: skip
    for name, active, patch, change, text in variants:
        if active and _feasible(courses, replace(request, **patch)):
            label = {"freeDays": "공강 요일", "avoidSlots": "피할 시간", "keepLunch": "점심시간 확보"}[name]
            conflicts.append(([name], f"{label} 조건 때문에 겹치지 않는 조합을 만들 수 없어요."))
            suggestions.append(Suggestion(text, change))
    if request.free_days and len(request.free_days) > 1:
        fewer = request.free_days[:-1]
        if _feasible(courses, replace(request, free_days=fewer)):
            day = _DAY[request.free_days[-1]]
            suggestions.append(Suggestion(f"{day}요일 공강만 빼 볼까요?", {"freeDays": list(fewer)}))
    return conflicts, suggestions
