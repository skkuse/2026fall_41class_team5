import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TranscriptRow:
    course_code: str
    course_name: str
    credits: float
    category: str
    semester: str
    needs_check: bool
    area: str = ""  # GLS 영역 (empty when the source has none)


_LINE = re.compile(r"(?P<code>[A-Z]{2,5}\d{3,4})\s+(?P<name>.+?)\s+(?P<credits>\d+(?:\.\d+)?)\s+(?P<category>\S+)$")
_SEMESTER = re.compile(r"(?:20\d{2})-[12]")


_IN_PROGRESS = ("수강중", "수강 중", "진행중", "in progress")


def parse_text(text: str, known_codes: set[str] | None = None) -> list[TranscriptRow]:
    return parse_with_progress(text, known_codes)[0]


def parse_with_progress(text: str, known_codes: set[str] | None = None) -> tuple[list[TranscriptRow], int]:
    """(completed rows, number of in-progress lines). In-progress courses are counted, never saved as completed."""
    rows: list[TranscriptRow] = []
    in_progress = 0
    semester = "unknown"
    for raw in text.splitlines():
        line = " ".join(raw.split())
        found_semester = _SEMESTER.search(line)
        if found_semester:
            semester = found_semester.group(0)
        if any(word in line.lower() for word in _IN_PROGRESS):
            in_progress += 1
            continue
        match = _LINE.search(line)
        if not match:
            continue
        code = match.group("code")
        rows.append(
            TranscriptRow(
                code,
                match.group("name"),
                float(match.group("credits")),
                match.group("category"),
                semester,
                known_codes is not None and code not in known_codes,
            )
        )
    return rows, in_progress


def pdf_text(data: bytes) -> str:
    """Text of a text-based PDF, in memory only. pdfplumber if installed, else a minimal built-in reader."""
    if not data.startswith(b"%PDF"):
        raise ValueError("PDF data is required")
    try:
        import io

        import pdfplumber
    except ImportError:
        return _basic_pdf_text(data)
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception:
        # pdfplumber is stricter than the deliberately tiny text-PDF fixtures and
        # some exports; retain the existing in-memory fallback for those PDFs.
        return _basic_pdf_text(data)


_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_TEXT_OP = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\bT[Jj*]\b|\bET\b|\bT[dD*]\b|'|\bBT\b")


def _basic_pdf_text(data: bytes) -> str:
    """Fallback for simple text PDFs: literal/hex strings in (Flate-compressed) content streams.

    Limits: no font ToUnicode/CID maps, so only PDFs that store text directly are readable.
    """
    import zlib

    lines: list[str] = []
    for body in _STREAM.findall(data):
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass
        current: list[str] = []
        for token in _TEXT_OP.findall(body):
            if token.startswith(b"("):
                raw = re.sub(rb"\\(.)", rb"\1", token[1:-1])
                current.append(raw.decode("utf-8", errors="replace"))
            elif token.startswith(b"<"):
                hexed = re.sub(rb"\s", b"", token[1:-1])
                if len(hexed) % 2 == 0 and hexed:
                    current.append(bytes.fromhex(hexed.decode()).decode("utf-8", errors="replace"))
            elif token in (b"Td", b"TD", b"T*", b"ET", b"'") and current:
                lines.append("".join(current))
                current = []
        if current:
            lines.append("".join(current))
    return "\n".join(lines)


def parse_pdf(data: bytes, known_codes: set[str] | None = None) -> list[TranscriptRow]:
    return parse_text(pdf_text(data), known_codes)
