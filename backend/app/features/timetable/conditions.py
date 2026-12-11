import re

from app.contracts.timetable import ParsedConditions

from . import review_prefs

_TOPICS = {
    "ai": ("ai", "인공지능", "AI"),
    "data": ("data", "데이터", "자료구조"),
    "software": ("software", "소프트웨어"),
}
_DAY_CHAR = {"월": "MON", "화": "TUE", "수": "WED", "목": "THU", "금": "FRI"}
_RUN = r"((?:[월화수목금](?:요일)?\s*(?:[,·/]|이랑|랑|하고|와|과|및)?\s*)+)"
_FREE = r"(?:공강|쉬|비워|비우|수업\s*없|수업\s*빼)"
# Days only count when they sit next to a free-day word, so '월요일 오전은 피하고' is not a free Monday.
_DAY_BEFORE = re.compile(_RUN + r"(?:은|는|에는|엔|에|만|도)?\s*(?:다\s*|모두\s*|전부\s*)?" + _FREE)  # 월수 공강
_DAY_AFTER = re.compile(r"(?:공강|쉬는\s*날)(?:은|는|일은|날은|요일은|으로|:)?\s*" + _RUN)  # 공강은 금요일로


def free_days_in(text: str) -> list[str]:
    """Free days the text names, in week order ('월수 공강', '화목 쉬고', '금공강', '공강은 금요일로')."""
    days = {
        _DAY_CHAR[ch]
        for rx in (_DAY_BEFORE, _DAY_AFTER)
        for m in rx.finditer(text)
        for ch in m.group(1)
        if ch in _DAY_CHAR
    }
    return [day for day in _DAY_CHAR.values() if day in days]


def parse_conditions(text: str, selected: ParsedConditions | None = None) -> ParsedConditions:
    """Parse only deterministic, explainable phrases; selected values win."""
    interests = [key for key, words in _TOPICS.items() if any(word.lower() in text.lower() for word in words)]
    free_days = free_days_in(text)
    keep_lunch = "점심" in text and any(word in text for word in ("비워", "확보", "피해", "없"))
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    min_credits = max_credits = None
    if numbers and "학점" in text:
        if any(word in text for word in ("이상", "최소", "적어도")):
            min_credits = numbers[0]
        elif any(word in text for word in ("이하", "최대", "까지")):
            max_credits = numbers[0]
        elif len(numbers) >= 2:
            min_credits, max_credits = numbers[:2]
    recognized = (
        interests or free_days or keep_lunch or min_credits is not None or max_credits is not None
        or review_prefs.parse(text)
    )  # fmt: skip
    notes = [] if recognized or not text.strip() else [text.strip()]
    parsed = ParsedConditions(
        interests=interests,
        freeDays=free_days,
        minCredits=min_credits,
        maxCredits=max_credits,
        keepLunch=keep_lunch,
        notes=notes,
    )
    if selected is None:
        return parsed
    return parsed.model_copy(
        update={
            "interests": selected.interests or parsed.interests,
            "freeDays": selected.freeDays or parsed.freeDays,
            "minCredits": selected.minCredits if selected.minCredits is not None else parsed.minCredits,
            "maxCredits": selected.maxCredits if selected.maxCredits is not None else parsed.maxCredits,
            "keepLunch": selected.keepLunch or parsed.keepLunch,
            "avoidSlots": selected.avoidSlots,
            "notes": parsed.notes,
        }
    )
