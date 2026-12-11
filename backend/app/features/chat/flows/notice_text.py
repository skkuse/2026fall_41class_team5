"""Shared rule helpers for the notice and scholarship flows: read a notice body, pick labelled lines, label checks.

Everything here is plain text rules over the stored notice body; nothing is invented. Dates shown in a headline
come only from `RealNotice.deadline` (the one deadline rule); period lines are quoted verbatim from the body.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from app.features.notices.repo import NoticeStore, RealNotice

MAX_BULLET = 120
WEEKDAYS = "월화수목금토일"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# numbering / bullets at the start of a line: "Ⅰ.", "1.", "가.", "1)", "①", "■", "▪", "-", "☞", "*"
_MARK = re.compile(r"^\s*(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.|\d{1,2}\s*[.)]|[가-하]\s*[.)]|\(\d{1,2}\)|[①-⑳]|[■□▪▶●○◆◇☞※*\-–·•★])\s*")
_DATE = re.compile(
    r"(?:20)?\d{2}\s*[.년/-]\s*\d{1,2}\s*[.월/-]\s*\d{1,2}"
    r"|\d{1,2}\s*월\s*\d{1,2}\s*일"
    r"|\d{1,2}\s*[./]\s*\d{1,2}\s*\.?\s*\(\s*[월화수목금토일]"
)
_APPLY = re.compile(r"신청|접수|모집|마감|제출|기간")
_NOT_APPLY = re.compile(
    r"발표|결과|수여식|면접|심사|지급|오리엔|기준일|(?:연수|프로그램|운영|행사|활동|교육|파견|수업)\s*기간|문의"
)
_PATH = re.compile(r"⇨|→|➔|=>|\s>\s|-\s*\[")
_PLACE = re.compile(r"GLS|홈페이지|사이트|https?://|www\.|킹고")
_METHOD_LABEL = re.compile(r"(?:신청|접수|제출|지원)\s*방법|접수처|신청\s*경로")
_TARGET_LABEL = re.compile(r"(?:신청|지원|선발|모집)\s*대상|대상자?$|응모\s*자격|지원\s*자격|자격\s*요건")
_COND_HEAD = re.compile(r"(?:지원|응모|신청)\s*자격|(?:선발|지원|신청|모집)\s*대상|자격\s*요건|^대상자?$")


@dataclass(frozen=True)
class Line:
    indent: int
    text: str  # without its numbering mark
    label: str  # text before the first ":" (or the whole text when there is none)
    value: str  # text after the first ":" ("" when there is none)


def official(url: str) -> bool:
    host = urlsplit(url or "").hostname or ""
    return host == "skku.edu" or host.endswith(".skku.edu")


def source(notice) -> tuple[str, str]:
    """(title, url) for FlowReply.sources: the official page, else "real:notice-<id>" (rendered without a link)."""
    return (notice.title, notice.url if official(notice.url) else f"real:notice-{notice.id}")


def body(store: NoticeStore, notice_id: int) -> str:
    """The stored body (read-only), e-mail addresses masked. '' when the DB or row is missing."""
    if not store.available():
        return ""
    try:
        db = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
        try:
            row = db.execute("SELECT body FROM notices WHERE id=?", (notice_id,)).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return ""
    return _EMAIL.sub("[email]", (row[0] if row else "") or "")


def titles(store: NoticeStore) -> list[tuple[int, str, str]]:
    """(id, title, posted_at) of every stored notice, newest first. Cheap: no body, no deadline parsing."""
    if not store.available():
        return []
    try:
        db = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
        try:
            rows = db.execute("SELECT id, title, posted_at FROM notices ORDER BY posted_at DESC, id DESC").fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    return [(int(i), str(t), str(p)) for i, t, p in rows]


def compact(text: str) -> str:
    return "".join((text or "").split())


def clip(text: str, n: int = MAX_BULLET) -> str:
    text = re.sub(r"\s+", " ", text or "").strip().replace("|", "/")
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def lines(text: str) -> list[Line]:
    out = []
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip())
        stripped = _MARK.sub("", raw, count=1).strip()
        stripped = _MARK.sub("", stripped, count=1).strip()  # "☞ 1)" style double marks
        if not stripped:
            continue
        parts = re.split(r"\s*[:：]\s*", stripped, maxsplit=1)
        if len(parts) == 2 and parts[0] and not re.search(r"\d$", parts[0]):  # "10:00" is a time, not a label
            out.append(Line(indent, stripped, parts[0].strip(), parts[1].strip()))
        else:
            out.append(Line(indent, stripped, stripped, ""))
    return out


def _parent(items: list[Line], index: int) -> Line | None:
    for j in range(index - 1, -1, -1):
        if items[j].indent < items[index].indent:
            return items[j]
    return None


def periods(text: str, limit: int = 3) -> list[str]:
    """Verbatim application-period lines ("1차 신청기간: 2026. 12. 14.(월) 10:00∼12. 18.(금) 18:00까지")."""
    items, out, seen = lines(text), [], set()
    for i, item in enumerate(items):
        if not _DATE.search(item.text):
            continue
        parent = _parent(items, i)
        label = item.label if item.value else ""
        context = f"{label} {parent.label if parent and not parent.value else ''}"
        if not _APPLY.search(context) or _NOT_APPLY.search(context):
            continue
        shown = item.value if item.value else item.text
        if parent and not parent.value and not _APPLY.search(label):
            label = parent.label
        label = _core(label) if len(label) > 15 else label
        line = clip(f"{label}: {shown}" if label else shown)
        key = compact(shown)
        if key in seen:
            continue
        seen.add(key)
        out.append(line)
        if len(out) >= limit:
            break
    return out


def methods(text: str, limit: int = 2) -> list[str]:
    """Where/how to apply: path lines (GLS ⇨ ... / site → ...) first, then lines labelled 신청방법/접수처."""
    items = lines(text)
    paths = [
        clip(i.value if i.value and _METHOD_LABEL.search(i.label) else i.text)
        for i in items
        if _PATH.search(i.text) and _PLACE.search(i.text) and not _DATE.search(i.text)
    ]
    labelled = []
    for n, item in enumerate(items):
        if not _METHOD_LABEL.search(item.label) or len(item.label) > 20:
            continue
        if item.value and not _DATE.search(item.value):
            labelled.append(clip(item.value))
        elif not item.value and n + 1 < len(items) and items[n + 1].indent > item.indent:
            child = items[n + 1]
            labelled.append(clip(child.text if _METHOD_LABEL.search(child.label) else f"{item.label}: {child.text}"))
    out: list[str] = []
    for line in paths or labelled:
        if line not in out:
            out.append(line)
    return out[:limit]


def targets(text: str, limit: int = 2) -> list[str]:
    """Who may apply: the first labelled 대상/자격 line, else the first lines under a 대상/자격 heading."""
    items = lines(text)
    for item in items:
        if item.value and _TARGET_LABEL.search(item.label) and len(item.label) <= 20:
            return [clip(item.value)]
    section = [s for s in condition_lines(text) if not s.startswith("[")]
    return [clip(s) for s in section[:limit]]


def condition_lines(text: str, max_lines: int = 30) -> list[str]:
    """Lines of the 지원자격 / 선발대상 / 응모자격 section(s), heading value included."""
    items, out = lines(text), []
    i = 0
    while i < len(items):
        head = items[i]
        if _COND_HEAD.search(_core(head.label)):
            if head.value:
                out.append(head.value)
            elif len(_core(head.label)) > 20:
                i += 1
                continue
            j = i + 1
            while j < len(items) and len(out) < max_lines:
                nxt = items[j]
                if nxt.indent <= head.indent and _is_heading(nxt, head):
                    break
                if nxt.value or nxt.label == nxt.text:  # skip empty "자격 요건:" sub-headings
                    out.append(nxt.text)
                j += 1
            i = j
            continue
        i += 1
    return out


def _core(label: str) -> str:
    """A label without its trailing parenthetical: "지원자격(가,나 중 1개 충족)" -> "지원자격"."""
    return re.sub(r"\s*\([^()]*\)$", "", label).strip()


def _is_heading(item: Line, head: Line) -> bool:
    return not item.text.startswith(("[", "(")) and len(item.label) <= 30


def verified_label(url: str, checks: dict[str, dict]) -> str:
    return "원문 확인됨" if (checks.get(url) or {}).get("ok") else "원문 미확인"


def when(iso: str | None, today: date) -> str:
    """'12/14(월) · D-3' from an ISO date; D-day is code: (deadline - today).days."""
    if not iso:
        return "마감일 미확인"
    d = date.fromisoformat(iso)
    left = (d - today).days
    dday = "D-day" if left == 0 else (f"D-{left}" if left > 0 else f"D+{-left}")
    return f"{d.year}-{d.month:02d}-{d.day:02d}({WEEKDAYS[d.weekday()]}) · {dday}"


def is_open(notice: RealNotice, today: date) -> bool:
    from app.features.collect.deadline import marked_closed

    if marked_closed(notice.title):
        return False
    return notice.deadline is None or date.fromisoformat(notice.deadline) >= today
