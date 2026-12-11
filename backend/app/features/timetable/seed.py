"""Synthetic fallback courses (used only when no real catalog DB is present). Periods follow contracts/periods.json."""

from .models import Course

SEED_COURSES = [
    Course("SWE-AI", "SWE3011", "인공지능개론", 3, "전공선택", (("MON", 1, 1), ("WED", 1, 1)), ("ai",)),
    Course("SWE-SE", "SWE3002", "소프트웨어공학개론", 3, "전공필수", (("TUE", 2, 2), ("THU", 2, 2)), ("software",)),
    Course("SWE-DS", "SWE2015", "자료구조개론", 3, "전공필수", (("MON", 4, 4), ("WED", 4, 4)), ("data",)),
    Course("GEC-EN", "GEC1002", "대학영어", 3, "교양필수", (("TUE", 5, 5), ("THU", 5, 5)), ()),
    Course("GEC-WR", "GEC1001", "글쓰기", 3, "교양필수", (("FRI", 1, 2),), ()),
]
