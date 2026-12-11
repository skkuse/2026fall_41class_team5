"""Parse board list pages and detail pages of the common CMS board (no author/PII kept)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urljoin, urlsplit

_DL = re.compile(r'<dl class="board-list-content-wrap[^"]*">(.*?)</dl>', re.S)
_ANCHOR = re.compile(r'<a\s+href="([^"]*)"[^>]*>(.*?)</a>', re.S)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_TAGS = re.compile(r"<[^>]+>")
_PRE = re.compile(r'<pre class="pre">(.*?)</pre>', re.S)
_BOX = re.compile(r'<dl class="board-write-box[^"]*">(.*?)</dl>', re.S)


@dataclass(frozen=True)
class ListItem:
    article_no: str
    title: str
    url: str
    posted_at: date


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", fragment))).strip()


def parse_list(page: str, base_url: str) -> tuple[list[ListItem], int]:
    """Return (items, failures). A row without title/article number/date is a failure, not guessed."""
    items: list[ListItem] = []
    failures = 0
    clean_base = base_url.split("?")[0]
    for block in _DL.findall(page):
        anchor = _ANCHOR.search(block)
        info = block[anchor.end() :] if anchor else block
        dm = _DATE.search(info)
        if not anchor or not dm:
            failures += 1
            continue
        href = html.unescape(anchor.group(1))
        article_no = (parse_qs(urlsplit(href).query).get("articleNo") or [""])[0]
        title = _clean(anchor.group(2))
        try:
            posted = date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
        except ValueError:
            failures += 1
            continue
        if not article_no or not title:
            failures += 1
            continue
        url = urljoin(clean_base, f"?mode=view&articleNo={article_no}")
        items.append(ListItem(article_no, title, url, posted))
    return items, failures


def parse_detail(page: str) -> str | None:
    """Body text of a notice, or None when the expected container is absent."""
    m = _PRE.search(page)
    if m:
        text = html.unescape(m.group(1)).strip()
        return text or None
    box = _BOX.search(page)
    if box:
        text = _clean(box.group(1).replace("게시글 내용", ""))
        return text or None
    return None
