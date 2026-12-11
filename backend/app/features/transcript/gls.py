"""GLS '개인별 수강/취득 과목 리스트' parser (SDD 5.2.1 TranscriptService).

Row = 전공 · 이수구분 · 년도 · 학기 · 학수번호 · 과목명 · 영역 · 학점 · 성적 · (대학원인정 · 비고 · 국제어).
For PDFs, the 과목명/영역 split uses glyph x-positions from the header row (names may contain spaces);
a line holding only 과목명/영역 text continues the previous row (wrapped cell). For pasted text the
영역 is the last token before 학점. Grades are read only to classify a row and are never returned:
'수강*' = this semester (counted, not completed), F/NP/U = not acquired. Name and student number in the
header are ignored. Everything happens in memory.
"""

import io
import re
from dataclasses import dataclass, field

from .parser import TranscriptRow

TITLE = "개인별 수강/취득 과목 리스트"
_ROW = re.compile(
    r"^(?P<maj>제\d전공|부전공|복수전공|연계전공|융합전공)?\s*(?P<cat>교양|전공|선택|DS|교직|일반선택)\s+"
    r"(?P<year>20\d{2})\s+(?P<sem>[12]\s*학기|[12]|겨울\S*|여름\S*)\s+(?P<code>[A-Z]{2,5}\d{3,4}[A-Z]?)\s+"
    r"(?P<rest>.+?)\s+(?P<credits>\d+(?:\.\d)?)(?:\s+(?P<grade>\S+))?(?:\s+.*)?$"
)
_SUBTOTAL = re.compile(r"-\s*수강\s+(?P<doing>\d+(?:\.\d)?)\s+취득학점:\s*(?P<done>\d+(?:\.\d)?)")
_NOT_ACQUIRED = {"F", "NP", "U", "FA"}
_AREA_FALLBACK_X = 280.0


@dataclass
class GlsResult:
    rows: list[TranscriptRow] = field(default_factory=list)
    in_progress: int = 0
    in_progress_credits: float = 0.0
    not_acquired: int = 0
    reported_acquired: float | None = None  # sum of the per-category '취득학점' subtotals
    reported_in_progress: float | None = None

    @property
    def credits_match(self) -> bool | None:
        if self.reported_acquired is None:
            return None
        done = sum(r.credits for r in self.rows)
        doing_ok = self.reported_in_progress is None or abs(self.in_progress_credits - self.reported_in_progress) < 0.05
        return abs(done - self.reported_acquired) < 0.05 and doing_ok


def is_gls(text: str) -> bool:
    return TITLE in text or bool(re.search(r"이수구분\s+년도\s+학기\s+학수번호", text))


def _category(m: re.Match) -> str:
    """'전공' for the first major; '전공(복수전공)' etc. when the GLS 전공 column names another major, so graduation
    rules can count second-major credits apart (the marker travels in the category text; contracts stay as they are)."""
    major = m.group("maj")
    return m.group("cat") if not major or major == "제1전공" else f"{m.group('cat')}({major})"


def _semester(year: str, sem: str) -> str:
    if sem.startswith("겨울"):
        return f"{year}-W"
    if sem.startswith("여름"):
        return f"{year}-S"
    return f"{year}-{sem[0]}"


class _Builder:
    def __init__(self, known_codes: set[str] | None):
        self.known = known_codes
        self.out = GlsResult()
        self._acq: list[float] = []
        self._doing: list[float] = []
        self.last: dict | None = None

    def subtotal(self, line: str) -> bool:
        m = _SUBTOTAL.search(line)
        if not m:
            return False
        self._doing.append(float(m.group("doing")))
        self._acq.append(float(m.group("done")))
        return True

    def row(self, m: re.Match, name: str, area: str) -> None:
        self.flush()
        grade = (m.group("grade") or "").strip()
        credits = float(m.group("credits"))
        if grade.startswith("수강"):
            self.out.in_progress += 1
            self.out.in_progress_credits += credits
            return
        if grade.upper() in _NOT_ACQUIRED:
            self.out.not_acquired += 1
            return
        self.last = {
            "code": m.group("code"), "name": name, "area": area, "credits": credits,
            "category": _category(m), "semester": _semester(m.group("year"), m.group("sem")),
        }  # fmt: skip

    def continue_last(self, name: str, area: str) -> None:
        if self.last is not None:
            self.last["name"] += name
            self.last["area"] += area

    def flush(self) -> None:
        if self.last is None:
            return
        x = self.last
        self.out.rows.append(
            TranscriptRow(
                x["code"],
                x["name"].strip(),
                x["credits"],
                x["category"],
                x["semester"],
                self.known is not None and x["code"] not in self.known,
                x["area"].strip(),
            )  # fmt: skip
        )
        self.last = None

    def result(self) -> GlsResult:
        self.flush()
        if self._acq:
            self.out.reported_acquired = round(sum(self._acq), 1)
            self.out.reported_in_progress = round(sum(self._doing), 1)
        return self.out


def parse_text(text: str, known_codes: set[str] | None = None) -> GlsResult:
    """Pasted GLS text: 영역 = last token before 학점 (GLS 영역 names carry no spaces)."""
    b = _Builder(known_codes)
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if b.subtotal(line):
            continue
        m = _ROW.match(line)
        if m:
            name, _, area = m.group("rest").rpartition(" ")
            b.row(m, name or area, area if name else "")
    return b.result()


def _lines(page) -> list[list[dict]]:
    rows: dict[int, list[dict]] = {}
    for w in page.extract_words():
        key = round(w["top"] / 3)  # same baseline within ~3pt
        rows.setdefault(key, []).append(w)
    return [sorted(ws, key=lambda w: w["x0"]) for _, ws in sorted(rows.items())]


def parse_pdf(data: bytes, known_codes: set[str] | None = None) -> GlsResult | None:
    """None when pdfplumber is missing or the PDF is not a GLS list (caller falls back to plain text)."""
    try:
        import pdfplumber
    except ImportError:
        return None
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception:
        return None
    with pdf:
        pages = [_lines(p) for p in pdf.pages]
    return parse_words(pages, known_codes)


def parse_words(pages: list[list[list[dict]]], known_codes: set[str] | None = None) -> GlsResult | None:
    """pages -> lines -> words ({'text', 'x0'}), left to right. None if this is not a GLS list."""
    if not any(is_gls(" ".join(w["text"] for w in line)) for lines in pages for line in lines[:12]):
        return None
    b = _Builder(known_codes)
    area_x = _AREA_FALLBACK_X
    name_x, credits_x = 190.0, 340.0
    for lines in pages:
        for words in lines:
            text = " ".join(w["text"] for w in words)
            header = {w["text"]: w["x0"] for w in words}
            if "학수번호" in header and "영역" in header:
                area_x = header["영역"] - 22
                credits_x = header.get("학점", credits_x + 7) - 7
                continue
            if b.subtotal(text):
                b.flush()
                continue
            m = _ROW.match(text)
            if m:
                code_i = next(i for i, w in enumerate(words) if w["text"] == m.group("code"))
                cells = [w for w in words[code_i + 1 :] if w["x0"] < credits_x]
                name = " ".join(w["text"] for w in cells if w["x0"] < area_x)
                area = " ".join(w["text"] for w in cells if w["x0"] >= area_x)
                b.row(m, name, area)
                continue
            if words and all(name_x <= w["x0"] < credits_x for w in words):  # wrapped 과목명/영역 cell
                b.continue_last(
                    "".join(w["text"] for w in words if w["x0"] < area_x),
                    "".join(w["text"] for w in words if w["x0"] >= area_x),
                )
            else:
                b.flush()
    return b.result()
