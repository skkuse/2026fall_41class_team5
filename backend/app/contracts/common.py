"""Shared primitives. Source: SDD 6.2 (error format), plan "HH:MM" change.

OWNER: P1 only. Any change needs a contract PR (see docs/CONTRACT_CHANGES.md).
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Day = Literal["MON", "TUE", "WED", "THU", "FRI"]
IsoDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]

ClubDivision = Literal[
    "performing_arts",
    "instrumental",
    "culture_creation",
    "hobby",
    "sports",
    "religion",
    "academic_social",
    "volunteer",
    "science_tech",
]


class ApiModel(BaseModel):
    """Base for every contract model. Fields with defaults are still ALWAYS sent in responses,
    so the generated OpenAPI/TS marks them required (no accidental `undefined` in the UI)."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


Period = Annotated[int, Field(ge=1, le=14)]


class Slot(ApiModel):
    """DG-8 (SDD 6.2/6.13): integer periods (교시). UI converts to clock time via contracts/periods.json."""

    day: Day
    startPeriod: Period
    endPeriod: Period

    @model_validator(mode="after")
    def _ordered(self):
        if self.endPeriod < self.startPeriod:
            raise ValueError("endPeriod must be >= startPeriod")
        return self


class FieldError(ApiModel):
    field: str
    message: str


class ErrorBody(ApiModel):
    # fields/retryable are genuinely optional in SDD Table 6.2 (omitted, not null)
    model_config = ConfigDict(json_schema_serialization_defaults_required=False)

    code: str
    message: str
    fields: list[FieldError] | None = None
    retryable: bool | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody
