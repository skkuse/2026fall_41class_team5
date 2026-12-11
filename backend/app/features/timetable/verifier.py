from dataclasses import dataclass
from itertools import combinations

from .models import Course
from .solver import _conflicts


@dataclass(frozen=True)
class Verification:
    valid: bool
    errors: tuple[str, ...] = ()


def verify_plan(
    plan: list[Course] | tuple[Course, ...], min_credits: float = 0, max_credits: float = 24
) -> Verification:
    errors: list[str] = []
    if len({course.code for course in plan}) != len(plan):
        errors.append("duplicate course")
    if any(_conflicts(a, b) for a, b in combinations(plan, 2)):
        errors.append("overlap between courses")
    credits = sum(course.credits for course in plan)
    if credits < min_credits:
        errors.append("below min credits")
    if credits > max_credits:
        errors.append("above max credits")
    return Verification(not errors, tuple(errors))
