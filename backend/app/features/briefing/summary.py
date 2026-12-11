"""Card summaries for crawled notices (SDD 5.2.4; NFR-PER-11 asks for one summary per notice).

The summary is an extract: the notice's first informative sentence, without the header that repeats the title, notes
(※), greetings, contact lines and links, cut at a word to `MAX_CHARS`. If the notice has only fields ("주최 : ..."),
the first few are joined. Before a user sees it, every summary passes `check` (rules are code, AGENTS.md): no contact
details or links, no number the notice does not state, at most `MAX_CHARS`. An LLM summary (`llm_summary`, one call
per notice text) passes the same check each time a card is shown, with the extract as its fallback.
"""

import hashlib
import re
from dataclasses import dataclass

MAX_CHARS = 100  # the home card shows three lines
_SCAN = 40  # informative units looked at per notice

_URL = re.compile(r"https?://\S+|www\.\S+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+82[- ]?)?0\d{1,2}[- .)]\s?\d{3,4}[- .]\d{4}(?!\d)")
_ID_NUMBER = re.compile(r"(?<!\d)\d{8,10}(?!\d)")  # student ids (P1 PIIMasker rule)
# Online meeting access: "ZOOM 876 9419 1690 (PW1202)", "비밀번호: 1234".
_ACCESS = re.compile(r"(?i)(?<!\d)\d{3}\s\d{3,4}\s\d{4}(?!\d)|\bpw\s*:?\s*\w*\d|비밀번호|암호|passcode|회의\s*id")
_NOTE = re.compile(r"^\(?\s*[※*]")
_BULLET = re.compile(r"^(?:[\s\-–•·■□○●◆◇▶▷►☞✓✔✅✨①-⑳ㅇㆍ]+(?=\S)|\(?\d{1,2}[.)]\s+|[가-하][.)]\s+)+")
# "...합니다." / "...예정입니다.)" end a sentence; "2026. 12. 16." does not.
_SENTENCE_END = re.compile(r"(?<=[다요]\.)\s+|(?<=[다요]\.\))\s+|(?<=[!?])\s+")
# "[제목 그대로] 본문...", "<행사명> 일시: ...": a leading header in brackets.
_LEAD_HEADER = re.compile(r"^[\[<【「『]+([^\]>】」』]{4,})[\]>】」』]+\s*")
_NARRATIVE = re.compile(r"(?:니다|세요|어요|아요|해요|다)[.!]?$")
_GREETING = re.compile(r"안녕하(?:세요|십니까)")
_HANGUL = re.compile(r"[가-힣]")
_NUMBER = re.compile(r"\d+")
_WORDS = re.compile(r"[^0-9A-Za-z가-힣]")

_CACHE: dict[tuple[str, str], str] = {}
_CACHE_MAX = 4096


@dataclass(frozen=True)
class Stored:
    """An LLM result kept per notice text: `summary` is '' when the model's text failed `check`."""

    summary: str
    topics: tuple[str, ...]


def text_key(title: str, body: str | None) -> str:
    """The notice text a summary was made from: a changed title or body is a new key (and a new summary)."""
    return hashlib.blake2b(f"{title}\0{body or ''}".encode(), digest_size=16).hexdigest()


def _contact(text: str) -> bool:
    return any(p.search(text) for p in (_URL, _EMAIL, _PHONE, _ID_NUMBER, _ACCESS))


def _norm(text: str) -> str:
    return _WORDS.sub("", text).lower()


def _is_header(sentence: str, title: str, heading: str) -> bool:
    """The title again, word for word or nearly ("2027학년도 1학기 학과진입 안내" under a longer title)."""
    words = _norm(sentence)
    if words in heading or (heading in words and len(words) <= len(heading) + 10):
        return True
    tokens = [_norm(w) for w in sentence.split() if _norm(w)]
    known = sum(token in heading for token in tokens)
    return len(sentence) <= len(title) + 10 and bool(tokens) and known / len(tokens) >= 0.8


def _without_header(sentence: str, heading: str) -> str:
    lead = _LEAD_HEADER.match(sentence)
    if lead and (_norm(lead[1]) in heading or heading in _norm(lead[1])):
        return sentence[lead.end() :]
    return sentence


def _units(title: str, body: str) -> list[str]:
    """Sentences and field lines that say something: no header, note, greeting, contact or English-only text.

    Checked per sentence, because many pages arrive as one long line.
    """
    heading = _norm(title)
    out: list[str] = []
    for line in body.splitlines():
        for sentence in _SENTENCE_END.split(" ".join(line.split())):
            sentence = _BULLET.sub("", _without_header(_BULLET.sub("", sentence), heading)).strip()
            if not sentence or _NOTE.match(sentence) or _contact(sentence) or sentence.startswith("문의"):
                continue
            if (
                len(sentence) < 8
                or not _HANGUL.search(sentence)
                or _GREETING.search(sentence)
                or _is_header(sentence, title, heading)
            ):
                continue
            out.append(sentence)
            if len(out) >= _SCAN:
                return out
    return out


def _fit(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    cut = text[: MAX_CHARS - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,·:") + "…"


def extract(title: str, body: str | None) -> str:
    units = _units(title, body or "")
    sentence = next((u for u in units if _NARRATIVE.search(u)), None)
    return _fit(sentence if sentence else " · ".join(units[:3]))


def check(text: str, title: str, body: str | None) -> list[str]:
    """Problems that keep a summary off the card (empty list = fine)."""
    if not text.strip():
        return ["empty"]
    problems = []
    if len(text) > MAX_CHARS:
        problems.append("too_long")
    if _contact(text):
        problems.append("contact")
    stated = set(_NUMBER.findall(f"{title}\n{body or ''}"))
    if any(number not in stated for number in _NUMBER.findall(text)):
        problems.append("unsupported_fact")  # a date, amount or count the notice does not state
    return problems


def card_summary(title: str, body: str | None, candidate: str | None = None) -> str:
    """`candidate` (a stored LLM summary) if it passes `check`, else the checked extract; '' when nothing passes.

    Cached per text within the process.
    """
    key = (text_key(title, body), candidate or "")
    if key not in _CACHE:
        text = " ".join((candidate or "").split())
        if not text or check(text, title, body):
            text = extract(title, body)
            text = "" if check(text, title, body) else text
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = text
    return _CACHE[key]
