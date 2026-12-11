from dataclasses import dataclass


@dataclass(frozen=True)
class Course:
    course_id: str
    code: str
    name: str
    credits: float
    category: str
    schedule: tuple[tuple[str, int, int], ...]
    topics: tuple[str, ...] = ()
    prerequisites: tuple[str, ...] = ()
    section: str = "41"
    classroom: str | None = "제1공학관 21101"
    professor: str | None = None
    lecture_id: str | None = None  # catalog lecture id (join key for review stats)
    tier: str = "home"  # home | ge | cross  (see ranking.py); graduate courses are never candidates
    rank: int = 0  # static relevance (department tier, special-lecture penalty, review boost)
    # Real clock blocks (day, start minute, end minute) from the catalog, e.g. 09:00-09:50 or 18:00-19:15.
    # Empty -> derived from `schedule` periods. `schedule` stays the periods that cover these blocks
    # (the API Slot is period-based); conflicts and conditions always use the minutes.
    times: tuple[tuple[str, int, int], ...] = ()


@dataclass(frozen=True)
class SolverRequest:
    min_credits: float = 9
    max_credits: float = 18
    free_days: tuple[str, ...] = ()
    avoid_slots: tuple[tuple[str, int, int], ...] = ()
    keep_lunch: bool = False
    completed_codes: frozenset[str] = frozenset()
    interests: tuple[str, ...] = ()
    needed_categories: tuple[str, ...] = ()  # categories the user still has to fill (graduation rules)
    preferred_codes: frozenset[str] = frozenset()  # missing required + recommended-this-term course codes
    commute: bool = False  # commuters: fewer campus days is better (SDD 5.2.5)
    review_prefs: tuple[str, ...] = ()  # review_prefs.PREFS keys ("no_team", "high_rating", ...)
    prefer_general: bool = False  # "교양 위주" (Ask Campus timetable chat): general-education sections first
    required_codes: frozenset[str] = frozenset()  # "그 과목은 꼭 넣고": one section of each code in every plan


@dataclass(frozen=True)
class SolverPlan:
    courses: tuple[Course, ...]
    total_credits: float
    engine: str = "dfs"  # "cp-sat" when OR-Tools found it (shown in notes as "solver: ...")

    def __iter__(self):
        return iter(self.courses)


@dataclass(frozen=True)
class Suggestion:
    text: str
    change: dict


class Infeasible(Exception):
    def __init__(self, conflicts: list[str], suggestions: list[Suggestion]):
        super().__init__("No timetable satisfies the requested constraints")
        self.conflicts = conflicts
        self.suggestions = suggestions
