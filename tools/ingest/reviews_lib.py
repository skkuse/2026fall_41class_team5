"""Shared helpers for the local review pipeline (stdlib only, no network).

Nothing here prints review text. Raw review text may only ever be written under private_data/.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import PurePosixPath

PARSER_VERSION = "reviews-html-v1"
MAX_RATIO = 100  # zip-bomb guard: uncompressed/compressed per entry and overall
MAX_ENTRIES = 20_000
MAX_TOTAL_BYTES = 2 * 1024**3
JUNK_PARTS = ("__MACOSX",)
JUNK_NAMES = (".DS_Store",)


# --------------------------------------------------------------------------- names
def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def clean_name(s: str) -> str:
    """Same replacement the collector applies to folder/file names ('·', '/', ':' -> '.')."""
    return re.sub(r"[·/:\\]", ".", nfc(s)).strip()


def norm_key(s: str | None) -> str:
    """Matching key: NFC, lowercase, drop whitespace, brackets and punctuation."""
    if not s:
        return ""
    s = nfc(s).lower()
    return re.sub(r"[\s\(\)\[\]{}（）·.,:/_\-]+", "", s)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def normalize_review_text(text: str) -> str:
    """Stable whitespace-normalized review text used only for local deduplication."""
    return re.sub(r"\s+", " ", nfc(text or "")).strip()


def review_fingerprint(
    lecture_id: str | None,
    text: str,
    semester_text: str | None = None,
    year: int | None = None,
    term: str | None = None,
    rating: float | None = None,
) -> str:
    """Fingerprint a review record without retaining its text in derived outputs.

    Lecture id and normalized body are always included.  Semester/date and rating are
    included when present so unrelated records with identical short text stay distinct.
    """
    body_hash = hashlib.sha256(normalize_review_text(text).encode("utf-8")).hexdigest()
    parts = [lecture_id or "", body_hash, semester_text or "", str(year or ""), term or "", str(rating or "")]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- zip safety
def decode_zip_name(info: zipfile.ZipInfo) -> str:
    """Zip names written by macOS/Windows tools are not always flagged UTF-8; try utf-8 then cp949."""
    if info.flag_bits & 0x800:
        return nfc(info.filename)
    raw = info.filename.encode("cp437")
    for enc in ("utf-8", "cp949"):
        try:
            return nfc(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return nfc(info.filename)


def unsafe_reason(name: str) -> str | None:
    """Why an entry path is unsafe, or None. Directories' trailing slash is ignored."""
    if "\x00" in name:
        return "nul-byte"
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        return "absolute-path"
    if "\\" in name:
        return "backslash"
    if ".." in PurePosixPath(name).parts:
        return "path-traversal"
    return None


def is_junk(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return any(p in JUNK_PARTS for p in parts) or (parts and (parts[-1] in JUNK_NAMES or parts[-1].startswith("._")))


@dataclass
class ZipReport:
    entries: int = 0
    files: int = 0
    uncompressed: int = 0
    compressed: int = 0
    ratio: float = 0.0
    max_entry_ratio: float = 0.0
    ext_mix: dict[str, int] = field(default_factory=dict)
    junk: int = 0
    issues: list[str] = field(default_factory=list)
    safe: bool = True


def audit_zip(zf: zipfile.ZipFile) -> ZipReport:
    """Metadata-only safety check. A zip with any issue is rejected as a whole (never partially extracted)."""
    rep = ZipReport()
    infos = zf.infolist()
    rep.entries = len(infos)
    if rep.entries > MAX_ENTRIES:
        rep.issues.append(f"too-many-entries:{rep.entries}")
    for i in infos:
        name = decode_zip_name(i)
        why = unsafe_reason(name)
        if why:
            rep.issues.append(f"{why}:{name[:60]}")
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            rep.issues.append(f"symlink:{name[:60]}")
        if i.flag_bits & 0x1:
            rep.issues.append("encrypted-entry")
        if i.is_dir():
            continue
        if is_junk(name):
            rep.junk += 1
            continue
        rep.files += 1
        rep.uncompressed += i.file_size
        rep.compressed += i.compress_size
        ext = PurePosixPath(name).suffix.lower() or "(none)"
        rep.ext_mix[ext] = rep.ext_mix.get(ext, 0) + 1
        if i.compress_size > 0:
            r = i.file_size / i.compress_size
            rep.max_entry_ratio = max(rep.max_entry_ratio, round(r, 1))
            if r > MAX_RATIO:
                rep.issues.append(f"entry-ratio>{MAX_RATIO}:{name[:60]}")
    if rep.compressed:
        rep.ratio = round(rep.uncompressed / rep.compressed, 1)
        if rep.ratio > MAX_RATIO:
            rep.issues.append(f"overall-ratio>{MAX_RATIO}")
    if rep.uncompressed > MAX_TOTAL_BYTES:
        rep.issues.append("total-size-too-large")
    rep.safe = not rep.issues
    return rep


# --------------------------------------------------------------------------- filename grammar
CODE_RE = re.compile(r"^[A-Z0-9]+-[0-9A-Z]+(?:,\s?[A-Z0-9]+-[0-9A-Z]+)*$")
NO_PROF = "(교수 미지정)"
ET_RE = re.compile(r"^ET_(\d+)(?:_(\d+))?$")


def parse_filename(stem: str) -> dict:
    """Infer fields from a file stem. Only fields that are really present are filled; others are None.

    Collector grammar: <univNo>-<listNo>-<line>_<college>_<dept>_<course>_<codes>_<professor>
    Anonymous grammar: ET_<everytimeLectureId>_<timestamp>
    """
    stem = nfc(stem)
    out: dict = {
        "grammar": "unknown",
        "college_no": None,
        "list_no": None,
        "line_no": None,
        "college": None,
        "department": None,
        "course_name": None,
        "codes": None,
        "professor": None,
        "lecture_id_fn": None,
        "snapshot_ts": None,
    }
    m = ET_RE.match(stem)
    if m:
        out.update(grammar="everytime-id", lecture_id_fn=m.group(1), snapshot_ts=m.group(2))
        return out
    parts = stem.split("_")
    head = re.match(r"^(\d+)-(\d+)-(\d+)$", parts[0]) if parts else None
    if head and len(parts) >= 6 and CODE_RE.match(parts[-2]):
        prof = parts[-1]
        out.update(
            grammar="collector",
            college_no=int(head.group(1)),
            list_no=int(head.group(2)),
            line_no=int(head.group(3)),
            college=parts[1],
            department="_".join(parts[2:-3]),
            course_name=parts[-3],
            codes=[c.strip() for c in parts[-2].split(",")],
            professor=None if norm_key(prof) == norm_key(NO_PROF) else prof,
        )
    return out


# --------------------------------------------------------------------------- html parsing
VOID = {"meta", "link", "br", "img", "input", "hr", "base", "area", "col", "source", "wbr"}
SEM_RE = re.compile(r"(\d{2})\s*년\s*(\d)\s*학기")
SEM_SEASON_RE = re.compile(r"(\d{2})\s*년\s*(여름|겨울)")
WIDTH_RE = re.compile(r"width:\s*([\d.]+)%")


@dataclass
class ParsedReview:
    semester_text: str | None = None
    year: int | None = None
    term: str | None = None
    rating: float | None = None
    upvotes: int | None = None
    text: str = ""


@dataclass
class ParsedPage:
    lecture_id: str | None = None
    title_name: str | None = None
    avg_rating: float | None = None
    avg_rating_from_stars: float | None = None
    reviews: list[ParsedReview] = field(default_factory=list)
    has_article_tab: bool = False
    noarticles_marker: bool = False
    login_page: bool = False


def _split_semester(s: str | None) -> tuple[int | None, str | None]:
    if not s:
        return None, None
    m = SEM_RE.search(s)
    if m:
        return 2000 + int(m.group(1)), m.group(2)
    m = SEM_SEASON_RE.search(s)
    if m:
        return 2000 + int(m.group(1)), {"여름": "summer", "겨울": "winter"}[m.group(2)]
    return None, None


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, frozenset[str]]] = []
        self.page = ParsedPage()
        self.cur: ParsedReview | None = None
        self._title = False
        self._buf: list[str] = []
        self._text_buf: list[str] | None = None
        self._sem_buf: list[str] | None = None
        self._up_buf: list[str] | None = None
        self._avg_buf: list[str] | None = None

    def _in(self, cls: str, tag: str | None = None) -> bool:
        return any(cls in c and (tag is None or t == tag) for t, c in self.stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = frozenset((a.get("class") or "").split())
        if tag == "title":
            self._title = True
        if tag == "meta" and a.get("property") == "og:url":
            m = re.search(r"/lecture/view/(\d+)", a.get("content") or "")
            if m and not self.page.lecture_id:
                self.page.lecture_id = m.group(1)
        if tag == "a":
            m = re.search(r"/lecture/view/(\d+)", a.get("href") or "")
            if m and not self.page.lecture_id:
                self.page.lecture_id = m.group(1)
        if tag == "br":
            if self._text_buf is not None:
                self._text_buf.append("\n")
            return
        if tag in VOID:
            return
        in_tab = self._in("article_tab")
        if tag == "div" and "article_tab" in classes:
            self.page.has_article_tab = True
        if tag == "p" and "noarticles" in classes:
            self.page.noarticles_marker = True
        if in_tab and tag == "div" and "article" in classes and self._in("articles"):
            self.cur = ParsedReview()
            self.page.reviews.append(self.cur)
        if in_tab and tag == "span" and "on" in classes and "style" in a:
            m = WIDTH_RE.search(a["style"])
            if m:
                stars = round(float(m.group(1)) / 20, 2)
                if self.cur is not None and self._in("rate"):
                    self.cur.rating = stars
                elif self.cur is None and self._in("average"):
                    self.page.avg_rating_from_stars = stars
        if self.cur is not None:
            if tag == "span" and "semester" in classes:
                self._sem_buf = []
            if tag == "span" and "posvote" in classes:
                self._up_buf = []
            if tag == "div" and "text" in classes:
                self._text_buf = []
        elif in_tab and tag == "span" and "title" in classes and self._in("average") and self.page.avg_rating is None:
            self._avg_buf = []
        self.stack.append((tag, classes))

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.handle_starttag(tag, attrs)
        elif tag not in VOID:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
            self.page.title_name = "".join(self._buf).strip() or None
        if tag in VOID:
            return
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx][0] == tag:
                popped = self.stack[idx:]
                del self.stack[idx:]
                break
        else:
            return
        for t, c in popped:
            if self.cur is not None:
                if t == "span" and "semester" in c and self._sem_buf is not None:
                    s = "".join(self._sem_buf).strip()
                    self.cur.semester_text = s or None
                    self.cur.year, self.cur.term = _split_semester(s)
                    self._sem_buf = None
                if t == "span" and "posvote" in c and self._up_buf is not None:
                    s = "".join(self._up_buf).strip()
                    if s.isdigit():
                        self.cur.upvotes = int(s)
                    self._up_buf = None
                if t == "div" and "text" in c and self._text_buf is not None:
                    self.cur.text = "".join(self._text_buf).strip()
                    self._text_buf = None
                if t == "div" and "article" in c and "article_header" not in c:
                    self.cur = None
            if t == "span" and "title" in c and self._avg_buf is not None:
                s = "".join(self._avg_buf).strip()
                try:
                    self.page.avg_rating = float(s)
                except ValueError:
                    pass
                self._avg_buf = None

    def handle_data(self, data):
        if self._title:
            self._buf.append(data)
        for buf in (self._text_buf, self._sem_buf, self._up_buf, self._avg_buf):
            if buf is not None:
                buf.append(data)


def parse_review_html(html: str) -> ParsedPage:
    p = _PageParser()
    p.feed(html)
    p.close()
    page = p.page
    t = page.title_name
    if t:
        t = re.sub(r"\s*-\s*에브리타임\s*$", "", nfc(t))
        t = re.sub(r"\s*강의실\s*$", "", t)
        page.title_name = t.strip() or None
    page.login_page = bool(page.title_name and "로그인" in page.title_name) or ("/login" in html[:2000])
    return page


def classify_parse(raw_size: int, html: str, page: ParsedPage | None) -> str:
    if raw_size == 0 or not html.strip():
        return "empty_file"
    head = html[:5000].lower()
    if "<html" not in head and "<!doctype" not in head:
        return "non_html"  # plain-text list/index files that ship inside the zips
    if page is None:
        return "parse_fail"
    if page.reviews:
        return "ok"
    if page.has_article_tab or page.noarticles_marker:
        return "no_reviews"
    return "parse_fail"
