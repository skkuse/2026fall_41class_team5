"""Profile and onboarding validation shared by the Real and Fake services."""

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.contracts import profile as P
from app.contracts.common import FieldError
from app.errors import ApiError
from app.features.profile.departments import validate_department

_OFFSET = re.compile(r"^D-\d{1,2}$")
_OPTIONS_FILE = Path(__file__).resolve().parents[4] / "contracts" / "onboarding-options.json"
OPTION_FIELDS = ("hobbies", "interests", "goals")


@lru_cache(maxsize=1)
def option_ids() -> dict[str, set[str]]:
    data = json.loads(_OPTIONS_FILE.read_text(encoding="utf-8"))
    return {k: {o["id"] for o in data[k]} for k in OPTION_FIELDS}


def _bad(field: str, message: str, top: str = "입력값을 확인해 주세요.") -> ApiError:
    return ApiError(400, "VALIDATION_ERROR", top, fields=[FieldError(field=field, message=message)])


def check_options(values) -> None:
    """Only the fields present in `values` (dict) are checked: department, admission year, option ids."""
    validate_department(values.get("department"))
    year = values.get("admissionYear")
    if year is not None and not (date.today().year - 30 <= year <= date.today().year):
        raise _bad("admissionYear", "입학년도가 올바르지 않아요.", "입학년도를 확인해 주세요.")
    for key in OPTION_FIELDS:
        unknown = [v for v in values.get(key) or [] if v not in option_ids()[key]]
        if unknown:
            raise _bad(key, f"알 수 없는 선택지예요: {', '.join(unknown)}")


def profile_changes(req: P.ProfileUpdate) -> dict:
    changes = req.model_dump(exclude_none=True)
    check_options(changes)
    for i, offset in enumerate(req.notifyOffsets or []):
        if not _OFFSET.fullmatch(offset):
            raise _bad(f"notifyOffsets.{i}", "D-3 같은 형식으로 입력해 주세요.")
    if "notifyOffsets" in changes:
        changes["notifyOffsets"] = list(dict.fromkeys(changes["notifyOffsets"]))
    for key in ("age", "gender", "commuteMinutes", "goalText"):
        if key in req.model_fields_set:
            changes[key] = getattr(req, key)
    if changes.get("goalText") is not None:
        changes["goalText"] = changes["goalText"].strip() or None
    if "admissionYear" in changes:
        changes["studentType"] = student_type(changes["admissionYear"])
    return changes


def student_type(year: int) -> P.StudentType:
    return "freshman" if year == date.today().year else "enrolled"
