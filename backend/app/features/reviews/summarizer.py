"""OFFLINE batch: AI review summaries (FR-F5-10, SDD 5.2.6 ReviewSummarizer). Never imported by the app.

    reviews.db (raw text, private_data, built by tools/ingest/ingest_reviews.py)
      -> per lecture with >= 3 reviews: canonical page (same choice as review_stats.json)
      -> LLM (TA shared key, see app/features/timetable/llm.py) -> JSON summary
      -> verify_summary(): schema/length, no verbatim copying, no contact data, tone consistent with the stats
      -> private_data/review_summaries.json  (gitignored; summaries only, no review text)

The app (reviews.service.summarize) only reads the JSON; a lecture without a verified, up-to-date entry keeps the
rule-based summary. Re-running skips lectures whose review count and model are unchanged.

    cd backend && python -m app.features.reviews.summarizer [--limit 50] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from app.features.timetable import llm

from .service import MIN_REVIEWS, private_dir

MAX_REVIEWS_PER_PROMPT = 40
MAX_REVIEW_CHARS = 300
COPY_WINDOW = 15  # a 15+ character run copied from one review counts as verbatim quoting
SUMMARY_MAX = 120
ITEM_MAX = 40
TONES = ("positive", "mixed", "negative")

SYSTEM = """너는 대학 강의평 요약기야. 주어진 후기들만 근거로 JSON 하나를 만들어.
규칙: 후기 문장을 그대로 옮기지 말고 네 말로 바꿔 써. 사람 이름·연락처·학번은 쓰지 마. 후기에 없는 내용은 쓰지 마.
교수의 건강·외모·나이·사생활처럼 수업과 상관없는 개인 이야기는 쓰지 마.
후기는 최근 학기 순으로 주어져. 최근 후기와 여러 사람이 공통으로 말한 점을 더 중요하게 봐.
장점과 단점이 서로 모순되지 않게 쓰고, 문장은 "~해요" 말투로 짧게 써.
스키마: {"summary": "120자 이내 한두 문장", "pros": ["40자 이내", 최대 3개], "cons": ["40자 이내", 최대 3개],
"workload": "과제·시험·팀플 부담을 40자 이내로", "tone": "positive" | "mixed" | "negative"}"""

# Private remarks about the instructor (health, looks, age, private life): an item is dropped, a summary is rejected.
_PERSONAL = re.compile(r"(교수|강사|선생)\S*\s?.{0,12}(건강|아프|아파|병환|투병|입원|외모|나이가|사생활|결혼|임신)")
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}|\d{8,}")


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _copied(text: str, reviews: list[str]) -> bool:
    t = _norm(text)
    if len(t) < COPY_WINDOW:
        return False
    windows = {t[i : i + COPY_WINDOW] for i in range(len(t) - COPY_WINDOW + 1)}
    return any(w in _norm(r) for r in reviews for w in windows)


def verify_summary(raw: object, stats: dict, reviews: list[str]) -> tuple[dict | None, list[str]]:
    """(clean summary, []) when it may be shown; (None, reasons) otherwise -> the app keeps the rule summary."""
    if not isinstance(raw, dict):
        return None, ["schema"]
    reasons: list[str] = []
    summary = raw.get("summary")
    workload = raw.get("workload")
    tone = raw.get("tone")
    lists = {k: raw.get(k) for k in ("pros", "cons")}
    if not isinstance(summary, str) or not summary.strip() or len(summary) > SUMMARY_MAX:
        reasons.append("summary")
    if not isinstance(workload, str) or len(workload) > ITEM_MAX:
        reasons.append("workload")
    if tone not in TONES:
        reasons.append("tone")
    for key, items in lists.items():
        if (
            not isinstance(items, list)
            or len(items) > 3
            or any(not isinstance(i, str) or len(i) > ITEM_MAX for i in items)
        ):
            reasons.append(key)
    if reasons:
        return None, reasons
    for key in lists:
        lists[key] = [i for i in lists[key] if not _PERSONAL.search(i)]  # type: ignore[union-attr]
    if _PERSONAL.search(summary) or _PERSONAL.search(workload):  # type: ignore[arg-type]
        reasons.append("personal")
    texts = [summary, workload, *lists["pros"], *lists["cons"]]  # type: ignore[misc]
    if any(_copied(t, reviews) for t in texts):
        reasons.append("verbatim")
    if any(_CONTACT.search(t) for t in texts):
        reasons.append("contact")
    mean = stats.get("mean_rating")
    if mean is not None and ((mean >= 4.0 and tone == "negative") or (mean < 3.0 and tone == "positive")):
        reasons.append("contradicts_rating")
    if reasons:
        return None, reasons
    return {
        "summary": summary.strip(),
        "pros": [p.strip() for p in lists["pros"] if p.strip()],  # type: ignore[union-attr]
        "cons": [c.strip() for c in lists["cons"] if c.strip()],  # type: ignore[union-attr]
        "workload": workload.strip(),
        "tone": tone,
    }, []


def canonical_pages(con: sqlite3.Connection) -> dict[str, str]:
    """lecture_key -> page sha256, chosen exactly like tools/ingest/review_stats.py (most reviews, then sha)."""
    best: dict[str, tuple[int, str]] = {}
    rows = con.execute(
        """SELECT f.lecture_key, p.sha256, p.n_reviews FROM files f JOIN pages p ON p.sha256 = f.sha256
           WHERE p.parse_status='ok' AND f.lecture_key IS NOT NULL GROUP BY f.lecture_key, p.sha256"""
    ).fetchall()
    for key, sha, n in rows:
        if key not in best or (n, sha) > best[key]:
            best[key] = (n, sha)
    return {key: sha for key, (_n, sha) in best.items()}


def review_texts(con: sqlite3.Connection, sha: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for text, fp in con.execute("SELECT text, fingerprint FROM reviews WHERE page_sha256=? ORDER BY idx", (sha,)):
        key = fp or _norm(text or "")
        if text and key not in seen:
            seen.add(key)
            out.append(text)
    return out


def _prompt(stats: dict, reviews: list[str]) -> str:
    sample = [r[:MAX_REVIEW_CHARS] for r in reviews[:MAX_REVIEWS_PER_PROMPT]]
    return json.dumps(
        {
            "course": stats.get("course_name"),
            "reviewCount": stats.get("review_count"),
            "meanRating": stats.get("mean_rating"),
            "reviews": sample,
        },
        ensure_ascii=False,
    )


def _write(out_path: Path, model: str, kept: dict[str, dict]) -> None:
    out = {
        "label": "ai",
        "model": model,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "lectures": kept,
        "export_contains_raw_text": False,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out_path)


def build(
    reviews_db: Path,
    stats_path: Path,
    out_path: Path,
    limit: int | None = None,
    dry_run: bool = False,
    workers: int = 1,
    save_every: int = 50,
) -> dict[str, int]:
    stats = json.loads(stats_path.read_text(encoding="utf-8"))["lectures"]
    try:
        previous = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    model = llm.model_name()
    kept: dict[str, dict] = dict(previous.get("lectures", {})) if previous.get("model") == model else {}
    counts = {"eligible": 0, "skipped_unchanged": 0, "summarized": 0, "rejected": 0, "llm_failed": 0}
    con = sqlite3.connect(reviews_db)
    pages = canonical_pages(con)
    jobs: list[tuple[str, dict, list[str]]] = []
    for key, row in sorted(stats.items()):
        lecture_id = row.get("catalog_lecture_id")
        n = int(row.get("review_count") or 0)
        if lecture_id is None or n < MIN_REVIEWS or key not in pages:
            continue
        counts["eligible"] += 1
        old = kept.get(str(lecture_id))
        if old and old.get("review_count") == n:
            counts["skipped_unchanged"] += 1
            continue
        if limit is not None and len(jobs) >= limit:
            continue
        if not dry_run:
            jobs.append((str(lecture_id), row, review_texts(con, pages[key])))
    con.close()
    if dry_run:
        return counts

    def run(job: tuple[str, dict, list[str]]) -> tuple[str, dict, list[str], object]:
        lecture_id, row, texts = job
        return lecture_id, row, texts, llm.chat_json(SYSTEM, _prompt(row, texts))

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for lecture_id, row, texts, raw in pool.map(run, jobs):  # results in job order: deterministic file
            done += 1
            if raw is None:
                counts["llm_failed"] += 1
            else:
                clean, _reasons = verify_summary(raw, row, texts)
                if clean is None:
                    counts["rejected"] += 1
                    kept.pop(lecture_id, None)
                else:
                    kept[lecture_id] = {**clean, "review_count": int(row.get("review_count") or 0)}
                    counts["summarized"] += 1
            if save_every and done % save_every == 0:
                _write(out_path, model, kept)  # checkpoint: a crash keeps finished lectures
                print(f"progress {done}/{len(jobs)}", flush=True)
    _write(out_path, model, kept)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reviews-db", type=Path, default=private_dir() / "reviews.db")
    ap.add_argument("--stats", type=Path, default=private_dir() / "review_stats.json")
    ap.add_argument("--out", type=Path, default=private_dir() / "review_summaries.json")
    ap.add_argument("--limit", type=int, default=None, help="at most this many LLM calls (cost guard)")
    ap.add_argument("--dry-run", action="store_true", help="count eligible lectures, call nothing")
    ap.add_argument("--workers", type=int, default=4, help="parallel LLM calls")
    args = ap.parse_args(argv)
    if not args.dry_run and not llm.available():
        print("LLM key not configured (CP_ALLOW_PAID_LLM=1 + OPENAI_API_KEY in backend/.env); try --dry-run.")
        return 1
    for path in (args.reviews_db, args.stats):
        if not path.is_file():
            print(f"missing input: {path.name}")
            return 1
    counts = build(args.reviews_db, args.stats, args.out, args.limit, args.dry_run, args.workers)
    print(" ".join(f"{k}={v}" for k, v in counts.items()))  # counts only, never review text
    return 0


if __name__ == "__main__":
    sys.exit(main())
