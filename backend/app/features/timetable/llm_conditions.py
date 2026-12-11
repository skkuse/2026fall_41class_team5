"""Natural-language timetable conditions via LLM, verified by code, with the rule parser as fallback (FR-F5-02).

Order of trust: values the user selected in the form > LLM values that passed verification > rule parser.
The LLM only proposes; this module decides (CON-005). A proposal is dropped field-by-field when it is not
grounded in the request text (a number that is not in the text, a weekday that is not mentioned) or does
not fit the contract (periods outside contracts/periods.json, credits outside 0-24, min > max).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.contracts import periods
from app.contracts.common import Slot
from app.contracts.timetable import ParsedConditions

from . import llm, review_prefs
from .conditions import _TOPICS, parse_conditions

LLM_NOTE = "자연어 조건을 AI로 해석하고 코드로 확인했어요. (conditions: llm)"
_DAY_CHARS = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금"}
_MAX_NOTES = 3
_MAX_TEXT = 100

SYSTEM = """너는 대학 시간표 조건 추출기야. 사용자의 한국어 요청에서 조건만 JSON으로 뽑아.
추측하지 말고 요청에 명시된 것만 넣어. 모르면 빈 값으로 둬.
스키마:
{"interests": [주제 키 중에서만: %(topics)s],
 "interestQuery": "관심 분야를 짧은 검색어로 (없으면 빈 문자열)",
 "freeDays": ["MON"|"TUE"|"WED"|"THU"|"FRI"],
 "minCredits": 숫자 또는 null, "maxCredits": 숫자 또는 null,
 "keepLunch": true|false,
 "avoidSlots": [{"day": "MON".., "startPeriod": 1-%(last)d, "endPeriod": 1-%(last)d}],
 "reviewPrefs": [강의평 선호 키 중에서만: %(prefs)s],
 "unapplied": ["반영할 수 없는 요청 조각 (최대 3개)"]}
교시표: %(periods)s. 점심 교시: %(lunch)s.
"오전 수업 싫어" 같은 말은 월~금 오전 교시를 avoidSlots로 바꿔.
팀플·과제·시험·발표가 적은 수업, 학점 잘 주는 수업(꿀강), 강의평 좋은 수업 요청은 reviewPrefs로 바꿔(unapplied에 넣지 마).
교수 선호처럼 스키마에 없는 건 unapplied에 넣어."""


@dataclass(frozen=True)
class Interpretation:
    conditions: ParsedConditions
    interest_query: str  # free-text interest for semantic search ("" = none)
    used_llm: bool
    review_prefs: tuple[str, ...] = ()  # review_prefs keys grounded in the request text


def _system_prompt() -> str:
    rows = periods.table()["periods"]
    return SYSTEM % {
        "topics": ", ".join(_TOPICS),
        "last": rows[-1]["period"],
        "periods": ", ".join(f"{r['period']}교시 {r['start']}-{r['end']}" for r in rows),
        "lunch": ", ".join(str(p) for p in periods.lunch_periods()),
        "prefs": ", ".join(f"{p.key}({p.label})" for p in review_prefs.PREFS),
    }


def _numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def _credits(value: object, text: str) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    value = float(value)
    return value if 0 <= value <= 24 and value in _numbers(text) else None


def _short(value: object) -> str:
    return value.strip()[:_MAX_TEXT] if isinstance(value, str) else ""


def verify(raw: dict, text: str) -> tuple[ParsedConditions, str, list[str]]:
    """Turn an untrusted LLM proposal into ParsedConditions. Returns (conditions, interest_query, dropped)."""
    dropped: list[str] = []
    interests = [t for t in raw.get("interests") or [] if isinstance(t, str) and t in _TOPICS]
    days = [d for d in raw.get("freeDays") or [] if d in _DAY_CHARS]
    free_days = [d for d in dict.fromkeys(days) if _DAY_CHARS[d] in text]
    if len(free_days) != len(dict.fromkeys(days)):  # one day not in the text: the reading is wrong, keep none
        free_days = []
        dropped.append("freeDays")
    min_c, max_c = _credits(raw.get("minCredits"), text), _credits(raw.get("maxCredits"), text)
    if (raw.get("minCredits") is not None and min_c is None) or (raw.get("maxCredits") is not None and max_c is None):
        dropped.append("credits")
    if min_c is not None and max_c is not None and min_c > max_c:
        min_c = max_c = None
        dropped.append("credits")
    last = periods.table()["periods"][-1]["period"]
    slots: list[Slot] = []
    for item in raw.get("avoidSlots") or []:
        try:
            slot = Slot.model_validate(item)
        except (ValidationError, TypeError, ValueError):
            dropped.append("avoidSlots")
            continue
        if slot.endPeriod > last:
            dropped.append("avoidSlots")
            continue
        if slot not in slots:
            slots.append(slot)
    notes = [s for s in (_short(n) for n in (raw.get("unapplied") or [])[:_MAX_NOTES]) if s]
    keep_lunch = raw.get("keepLunch") is True and "점심" in text
    conditions = ParsedConditions(
        interests=interests,
        freeDays=free_days,  # type: ignore[arg-type]
        minCredits=min_c,
        maxCredits=max_c,
        keepLunch=keep_lunch,
        avoidSlots=slots,
        notes=notes,
    )
    return conditions, _short(raw.get("interestQuery")), dropped


def _merge(llm_c: ParsedConditions, rule_c: ParsedConditions, selected: ParsedConditions | None) -> ParsedConditions:
    def pick(field: str):
        sel = getattr(selected, field) if selected is not None else None
        if sel not in (None, [], False):
            return sel
        if field == "freeDays" and rule_c.freeDays:  # code decides free days when it can read them (CON-005)
            return rule_c.freeDays
        mine = getattr(llm_c, field)
        return mine if mine not in (None, [], False) else getattr(rule_c, field)

    fields = ("interests", "freeDays", "minCredits", "maxCredits", "keepLunch", "avoidSlots")
    return ParsedConditions(**{f: pick(f) for f in fields}, notes=list(llm_c.notes))


def interpret(text: str, selected: ParsedConditions | None = None) -> Interpretation:
    rule = parse_conditions(text, selected)
    rule_prefs = review_prefs.parse(text)
    if not text.strip() or not llm.available():
        return Interpretation(rule, "", False, rule_prefs)
    raw = llm.chat_json(_system_prompt(), json.dumps({"request": text}, ensure_ascii=False))
    if not raw:
        return Interpretation(rule, "", False, rule_prefs)
    prefs = tuple(dict.fromkeys((*review_prefs.grounded(raw.get("reviewPrefs"), text), *rule_prefs)))
    proposed, query, _dropped = verify(raw, text)
    rule_only = parse_conditions(text)
    merged = _merge(proposed, rule_only, selected)
    if selected is not None:
        merged = merged.model_copy(update={"avoidSlots": selected.avoidSlots or merged.avoidSlots})
    merged = merged.model_copy(update={"notes": [*merged.notes, LLM_NOTE]})
    return Interpretation(merged, query, True, prefs)
