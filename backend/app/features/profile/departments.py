"""Official undergraduate affiliations shared by both profile service modes."""

import json
from functools import cache
from pathlib import Path

from app.contracts.common import FieldError
from app.errors import ApiError

_CATALOG = Path(__file__).resolve().parents[4] / "data" / "academic" / "departments.json"


@cache
def _campuses_by_department() -> dict[str, str]:
    data = json.loads(_CATALOG.read_text(encoding="utf-8"))
    return {row["name"]: row["campus"] for row in data["departments"]}


def department_names() -> list[str]:
    return list(_campuses_by_department())


def validate_department(department: str | None) -> None:
    if department is not None and department not in _campuses_by_department():
        raise ApiError(
            400,
            "VALIDATION_ERROR",
            "학과를 확인해 주세요.",
            fields=[FieldError(field="department", message="목록에 없는 학과예요.")],
        )


def department_campus(department: str) -> str | None:
    campus = _campuses_by_department().get(department)
    # A multi-campus affiliation does not identify the student's campus.
    return None if campus == "both" else campus
