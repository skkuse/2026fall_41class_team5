from __future__ import annotations

import json
import os
from pathlib import Path


class ReviewStatsTool:
    source_prefix = "reviews:"

    def __init__(self, path: str | Path | None = None):
        self.path = Path(
            path
            or os.getenv("CP_REVIEW_STATS")
            or Path(__file__).resolve().parents[4] / "private_data" / "review_stats.json"
        )

    def for_courses(self, courses: list[dict[str, object]]) -> list[dict[str, object]]:
        if not self.path.is_file():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        lectures = data.get("lectures", {})
        by_id = {str(x.get("catalog_lecture_id")): x for x in lectures.values()}
        by_name = {(str(x.get("course_name")), str(x.get("professor"))): x for x in lectures.values()}
        out = []
        for course in courses:
            stat = by_id.get(str(course.get("lecture_id"))) or by_name.get(
                (str(course.get("name")), str(course.get("professor")))
            )
            if stat:
                out.append(
                    {
                        "course": course,
                        "review_count": int(stat.get("review_count", 0)),
                        "low_sample": bool(stat.get("low_sample", False)),
                        "rating": stat.get("mean_rating"),
                        "mentions": stat.get("keyword_mentions", {}),
                    }
                )
        return out

    def source(self, count: int) -> str:
        return f"reviews: {count} reviews (rule-based)"
