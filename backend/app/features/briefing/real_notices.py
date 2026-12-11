"""Real (crawled) notices as Today's Pick candidates. Scores are code-based (CON-005); nothing is invented.

Rows come from the read-only `NoticeStore`. Per-user relevance uses the user's onboarding interests
(topics.yaml + config/notices/interest_keywords.yaml) and department; freshness feeds the trend slot.
"""

import sqlite3
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from app.features.collect.deadline import extract_deadline, marked_closed
from app.features.notices import NoticeStore
from app.features.notices.repo import REAL_ID_OFFSET, RealNotice

from . import relevance, summary
from .scoring import curation_config

_CONFIG = Path(__file__).resolve().parents[3] / "config"
MAX_REAL = 20
_INTEREST_LABELS = {  # contracts/onboarding-options.json interests (display only)
    "ai_data": "AI·데이터", "software": "소프트웨어", "scholarship": "장학", "exchange": "교환·어학",
    "career": "진로·취업", "startup": "창업", "research": "연구", "volunteer": "봉사",
    "arts_culture": "문화예술", "sports": "스포츠",
}  # fmt: skip


def interest_keywords() -> dict[str, tuple[str, ...]]:
    return relevance.interest_keywords()


def interest_labels() -> dict[str, str]:
    return dict(_INTEREST_LABELS)


def _onboarding_score(tags: dict[str, str], interests: list[str]) -> float:
    """Neutral without interests; low when nothing matches; title match > body-only match; +extra per further match."""
    cfg = curation_config()["interest"]
    if not interests:
        return cfg["neutral"]
    hits = [tags[i] for i in interests if i in tags]
    if not hits:
        return cfg["none"]
    best = cfg["title"] if "title" in hits else cfg["body"]
    return min(1.0, best + cfg["extra"] * (len(hits) - 1))


def _interest(tags: dict[str, str], interests: list[str], learned: dict[str, float] | None) -> tuple[float, str | None]:
    """(score, reason label). Learned weights (FR-F3-02) work next to the onboarding interests:

    * a liked topic scores like an onboarding interest scaled by weight / learned_full_weight (capped at 1), so a
      topic the user keeps pinning or opening catches up with what they picked at onboarding;
    * the most disliked topic on the notice scales the score down by its weight (-0.5 halves it).
    """
    cfg = curation_config()["interest"]
    learned = learned or {}
    score = _onboarding_score(tags, interests)
    matched = [i for i in interests if i in tags]
    label = f"관심: {_INTEREST_LABELS.get(matched[0], matched[0])}" if matched else None
    for tag, where in sorted(tags.items()):
        weight = learned.get(tag, 0.0)
        lifted = cfg["title" if where == "title" else "body"] * min(1.0, weight / cfg["learned_full_weight"])
        if weight > 0 and lifted > score:
            score, label = lifted, f"최근 관심: {_INTEREST_LABELS.get(tag, tag)}"
    worst = min((learned.get(tag, 0.0) for tag in tags), default=0.0)
    if worst < 0:
        score *= 1 + worst
    return max(0.0, min(1.0, score)), label


def interest_score(tags: dict[str, str], interests: list[str], learned: dict[str, float] | None = None) -> float:
    return _interest(tags, interests, learned)[0]


def freshness(posted_at: str, today: date) -> float:
    try:
        age = (today - date.fromisoformat(posted_at)).days
    except ValueError:
        return 0.0
    return max(0.0, min(1.0, 1.0 - max(age, 0) / curation_config()["freshness_days"]))


def _extras(store: NoticeStore, ids: list[int]) -> dict[int, tuple[str, str, str, str | None]]:
    """collected_at, updated_at, the full body (tagging and deadline only; never returned) and content_hash."""
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    try:
        db = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
        try:
            rows = db.execute(
                f"SELECT id, collected_at, updated_at, body, content_hash FROM notices WHERE id IN ({marks})", ids
            )
            return {r[0]: (r[1], r[2], r[3] or "", r[4]) for r in rows}
        finally:
            db.close()
    except sqlite3.Error:
        return {}


_DEADLINES: dict[tuple[str, date | None], tuple[str | None, bool]] = {}  # (content_hash, day) -> result
_DEADLINES_MAX = 4096


def notice_deadline(
    notice: RealNotice, body: str | None, content_hash: str | None = None, today: date | None = None
) -> tuple[str | None, bool]:
    """Closing date re-read from the notice text (issue #1), cached per content hash and day within the process.

    With `today`, a notice with several closing dates shows the next one not yet past (`extract_deadline`).

    The crawler's stored `deadline` column came from older extractor versions and has been wrong (D-355), so it
    is not used; the same rules then fix already-collected notices without a re-crawl.
    """
    key = (content_hash, today)
    if content_hash and key in _DEADLINES:
        return _DEADLINES[key]
    result = _extract(notice, body, today)
    if content_hash:
        if len(_DEADLINES) >= _DEADLINES_MAX:
            _DEADLINES.clear()
        _DEADLINES[key] = result
    return result


def _extract(notice: RealNotice, body: str | None, today: date | None) -> tuple[str | None, bool]:
    try:
        value, certain = extract_deadline(notice.title, body or notice.excerpt or "", notice.posted_at, today)
    except ValueError:  # unparsable posted_at
        return None, False
    return (value.isoformat(), certain) if value else (None, False)


def _candidates(store: NoticeStore) -> list[tuple[RealNotice, list[str], list[RealNotice]]]:
    """Newest first, one entry per distinct title: (newest copy, every source board, every copy newest first)."""
    groups: dict[str, tuple] = {}
    for n in store.recent(200):
        key = "".join(n.title.split()).lower()
        if key in groups:
            groups[key][1].append(n.source_id)
            groups[key][2].append(n)
        else:
            groups[key] = (n, [n.source_id], [n])
    return list(groups.values())


def _group_text(copies: list[RealNotice], extras: dict, today: date | None = None) -> tuple[str, str | None, bool]:
    """Body and deadline shared by mirrored copies (newest first): the first body, and the first confirmed deadline,
    else the first hint (one board's short copy must not hide another board's stated deadline)."""
    texts = [extras.get(c.id, (None, None, "", None))[2:] for c in copies]
    body = next((b for b, _ in texts if b), "")
    hint = None
    for copy, (own, digest) in zip(copies, texts, strict=True):
        deadline, certain = notice_deadline(copy, own, digest, today)
        if deadline and certain:
            return body, deadline, True
        hint = hint or deadline
    return body, hint, False


def open_texts(today: date, store: NoticeStore | None = None) -> list[tuple[str, str]]:
    """(title, body) of each notice group not past a confirmed deadline, newest first: the texts cards summarize."""
    store = store or NoticeStore()
    if not store.available():
        return []
    first = _candidates(store)
    extras = _extras(store, [c.id for _, _, copies in first for c in copies])
    out = []
    for n, _, copies in first:
        body, deadline, certain = _group_text(copies, extras, today)
        if not (deadline and certain and deadline < today.isoformat()):
            out.append((n.title, body))
    return out


def _states_other_deadline(text: str, posted_at: str, deadline: str, today: date | None) -> bool:
    try:
        said, certain = extract_deadline("", text, posted_at, today)
    except ValueError:  # unparsable posted_at
        return False
    return bool(said and certain and said.isoformat() != deadline)


def _card_text(
    n: RealNotice,
    body: str,
    stored: Mapping[str, summary.Stored] | None,
    deadline: str | None,
    certain: bool,
    today: date | None,
) -> tuple[str, tuple[str, ...]]:
    """The card summary and the LLM's topics. A stored LLM summary is shown only if it still passes the check and
    does not state another closing date than the card's confirmed one (the D-day is code; a stage that has passed
    makes "12/11까지 신청" stale), else the extract."""
    saved = (stored or {}).get(summary.text_key(n.title, body))
    if saved is None:
        return summary.card_summary(n.title, body), ()
    text = saved.summary
    if text and deadline and certain and _states_other_deadline(text, n.posted_at, deadline, today):
        text = ""
    return summary.card_summary(n.title, body, text or None), saved.topics


def relevance_fields(
    title: str,
    body: str | None,
    sources: list[str],
    user: dict,
    reg: relevance.Registry | None = None,
    topics: Iterable[str] = (),
) -> dict | None:
    """Per-user target/interest scores and the reason wording for them; None = another department's notice.

    `topics` (the LLM's, from the stored summary) count like a body keyword match, never like a title match.
    """
    reg = reg or relevance.registry()
    level = relevance.match_level(user.get("department"), relevance.audience(title, sources, reg), reg)
    if level == "other":  # stays out of this user's briefing (still reachable via search / Ask Campus)
        return None
    target_cfg = curation_config()["target"]
    tags = relevance.topic_tags(title, body)
    for topic in topics:
        tags.setdefault(topic, "body")
    score, label = _interest(tags, user.get("interests", []), user.get("learned"))
    return {
        "target_score": {"department": target_cfg["department"], "college": target_cfg["college"]}.get(
            level, target_cfg["school"]
        ),
        "target_label": {"department": "내 학과 공지", "college": "내 단과대 공지"}.get(level),
        "interest_score": score,
        "interest_label": label,
    }


def real_rows(
    user: dict,
    today: date,
    store: NoticeStore | None = None,
    reg: relevance.Registry | None = None,
    stored: Mapping[str, summary.Stored] | None = None,
) -> list[dict]:
    store = store or NoticeStore()
    if not store.available():
        return []
    reg = reg or relevance.registry()
    first = _candidates(store)
    extras = _extras(store, [c.id for _, _, copies in first for c in copies])
    rows = []
    for n, sources, copies in first:
        if marked_closed(n.title):  # FR-F3-05: "(완료)", "[마감]" in the title
            continue
        collected, updated, *_ = extras.get(n.id, (None, None, "", None))
        body, deadline, certain = _group_text(copies, extras, today)
        if deadline and certain and deadline < today.isoformat():  # an unconfirmed date never hides a notice
            continue
        text, topics = _card_text(n, body, stored, deadline, certain, today)
        fields = relevance_fields(n.title, body or n.excerpt, sources, user, reg, topics)
        if fields is None:
            continue
        rows.append(
            {
                "briefing_id": n.briefing_id,
                "title": n.title,
                "summary": text,
                "source_url": n.url,
                "deadline": deadline,
                "deadline_certain": int(certain),
                **fields,
                "trend_score": freshness(n.posted_at, today),
                "trend_label": "새 공지",
                "guide_card_id": None,
                "label": n.label,
                "posted_at": n.posted_at,
                "collected_at": collected,
                "updated_at": updated,
            }
        )
        if len(rows) >= MAX_REAL:
            break
    return rows


def real_row(
    notice_id: int,
    today: date,
    store: NoticeStore | None = None,
    stored: Mapping[str, summary.Stored] | None = None,
) -> dict | None:
    store = store or NoticeStore()
    n = store.get(notice_id - REAL_ID_OFFSET) if store.available() else None
    if n is None:
        return None
    key = "".join(n.title.split()).lower()
    copies = next((c for _, _, c in _candidates(store) if "".join(c[0].title.split()).lower() == key), [n])
    body, deadline, certain = _group_text(copies, _extras(store, [c.id for c in copies]), today)
    text, topics = _card_text(n, body, stored, deadline, certain, today)
    return {
        "briefing_id": n.briefing_id,
        "title": n.title,
        "summary": text,
        "topics": list(topics),  # the LLM's, for preference learning (FR-F3-02)
        "source_url": n.url,
        "deadline": deadline,
        "deadline_certain": int(certain),
        "guide_card_id": None,
        "label": n.label,
        "posted_at": n.posted_at,
    }
