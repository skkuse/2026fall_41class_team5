"""Read 복수전공 / 편입 status from the timetable request ("경영학과 복수전공이야", "편입생이에요", "복전 포기했어").

The P4 profile has no field for these, so the timetable remembers what the student says (store.academic_status).
Rules only (deterministic); a department name must match a department that has a graduation rule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import graduation, graduation_table

_DOUBLE = r"(?:복수\s?전공|복전|이중\s?전공|제?2\s?전공)"
_NEGATE = r"(?:안\s?해|안\s?함|안\s?하|포기|취소|그만|없|아니)"
_DROP_DOUBLE = re.compile(_DOUBLE + r".{0,6}" + _NEGATE)
_TRANSFER_NO = re.compile(r"편입.{0,6}(?:아니|안\s?했|아냐)")
_TRANSFER = re.compile(r"편입(?:생|학생|했|해서|으로|학|이에요|이야|입니다)")
_SUFFIX = re.compile(r"(학과|학부|과|전공|계열)$")


@dataclass(frozen=True)
class StatusChange:
    second_major: str | None = None  # department name to set
    drop_second_major: bool = False
    transfer: bool | None = None

    @property
    def empty(self) -> bool:
        return self.second_major is None and not self.drop_second_major and self.transfer is None


def _department(token: str) -> str | None:
    """'경영학과'/'경영'/'경영학' -> '경영학과' when exactly one department matches (no guessing between several)."""
    key = re.sub(r"(을|를|으로|로|도|은|는)$", "", graduation_table.norm(token))
    if not key:
        return None
    names = [n for n in graduation.departments_with_rules() if not n.endswith("계열")]
    exact = [n for n in names if graduation_table.norm(n) == key]
    if exact:
        return exact[0]
    stem = _SUFFIX.sub("", key)
    if len(stem) < 2:
        return None
    hits = [n for n in names if _SUFFIX.sub("", graduation_table.norm(n)) in (stem, stem + "학")]
    if not hits:
        hits = [n for n in names if graduation_table.norm(n).startswith(stem)]
    return hits[0] if len(hits) == 1 else None


def parse(text: str) -> StatusChange:
    text = text or ""
    second = None
    drop = bool(_DROP_DOUBLE.search(text))
    if not drop:
        for m in re.finditer(r"([가-힣A-Za-z·.]{2,20})\s*(?:을|를|으로|로)?\s*" + _DOUBLE, text):
            second = _department(m.group(1))
            if second:
                break
    transfer = False if _TRANSFER_NO.search(text) else True if _TRANSFER.search(text) else None
    return StatusChange(second, drop, transfer)


def merged(current: dict, change: StatusChange) -> dict:
    out = dict(current)
    if change.drop_second_major:
        out["secondMajor"] = None
    elif change.second_major:
        out["secondMajor"] = change.second_major
    if change.transfer is not None:
        out["transfer"] = change.transfer
    return out


def note(status: dict) -> str | None:
    parts = ([f"복수전공 {status['secondMajor']}"] if status.get("secondMajor") else []) + (
        ["편입생"] if status.get("transfer") else []
    )
    if not parts:
        return None
    return (
        f"졸업요건에 {' · '.join(parts)} 기준을 적용했어요. 바뀌었으면 요청에 '복수전공 안 해'나 '편입생 아니야'라고 "
        "적어 주세요. (graduation: status)"
    )
