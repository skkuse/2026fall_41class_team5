"""Step 6: derived, rule-based statistics per lecture -> private_data/review_stats.json.

Only counts / means / keyword-mention frequencies are exported. No review text, no snippets. These are
rule-based summaries (CON-005 style: rules are code, not LLM) and are labelled as such.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from .catalog_match import CatalogIndex, CatalogSource, SubjectsCsvCatalog
from .reviews_lib import review_fingerprint

LOW_SAMPLE = 5
JOIN_TIERS = ("exact_section", "professor_course", "course_only", "ambiguous", "unresolvable")
# keyword-mention rules: share of reviews that mention the topic (NOT sentiment, NOT a quality judgement)
TAGS: dict[str, re.Pattern] = {
    "assignment": re.compile(r"과제|레포트|리포트|report"),
    "team_project": re.compile(r"조모임|팀플|팀 ?프로젝트|조별"),
    "exam": re.compile(r"시험|중간고사|기말고사|중간|기말"),
    "quiz": re.compile(r"퀴즈"),
    "attendance": re.compile(r"출석|출결"),
    "presentation": re.compile(r"발표"),
    "practice_lab": re.compile(r"실습|코딩|프로그래밍"),
    "grade_generous": re.compile(r"학점.{0,6}(잘|후|너그|넉넉)|(성적|학점)\s*(을|은)?\s*잘\s*(주|줌)"),
    "grade_strict": re.compile(r"학점.{0,6}(짜|박|낮|어렵|안\s*나)|(성적|학점).{0,4}(짜게|박하)"),
    "recommend": re.compile(r"(?<!비)추천"),
    "not_recommend": re.compile(r"비추"),
}


# Finer rules, counted per review (a review is counted once per cue): what the review SAYS about exams, assignments,
# attendance and teaching style. A cue that no review mentions is "not mentioned", never "absent" (no verdict).
CUES: dict[str, re.Pattern] = {
    "exam_essay": re.compile(r"서술형|주관식|논술"),
    "exam_mcq": re.compile(r"객관식|사지선다|4지선다|오엑스|(?<![A-Za-z])(?:OX|ox)(?![A-Za-z])"),
    "exam_openbook": re.compile(r"오픈\s*북|open\s*book|자료\s*(참고|지참|보고)|컨닝\s*페이퍼|커닝\s*페이퍼"),
    "exam_none_said": re.compile(r"시험\s*(은|이)?\s*(없|안\s*(봄|본|보)|대체)|(중간|기말)\s*(고사)?\s*(은|이)?\s*(없|안\s*(봄|본|보)|대체)"),
    "assignment_many": re.compile(r"(과제|레포트|리포트).{0,6}(많|폭탄|매주|버겁|부담)"),
    "assignment_few": re.compile(r"(과제|레포트|리포트).{0,6}(적(?:은|어|고|음|지|게|다|네|습)|없|가볍|거의\s*없)"),
    "attendance_strict": re.compile(r"출석.{0,6}(엄|철저|빡|중요|호명|전자출결|확인)"),
    "attendance_lenient": re.compile(r"출석.{0,6}(안\s*부|안\s*함|자유|느슨|체크\s*안|불필요)"),
    "online_lecture": re.compile(r"온라인|녹화|비대면|동영상|이러닝|e-?learning"),
    "discussion": re.compile(r"토론|토의|수업\s*중\s*발표"),
}
SEMESTER_TOPICS = ("assignment", "team_project", "exam", "attendance", "presentation", "quiz", "practice_lab")


def cue_hits(text: str) -> list[str]:
    return [c for c, rx in CUES.items() if rx.search(text)]


def tag_hits(text: str) -> list[str]:
    return [t for t, rx in TAGS.items() if rx.search(text)]


def _semester_key(year, term) -> tuple[int, str]:
    return (year or 0, {"1": "1", "summer": "2", "2": "3", "winter": "4"}.get(term or "", "0"))


def _join_tier(method: str | None, confidence: float | None, lecture_id: str | None) -> str:
    if method == "lecture_id" and confidence == 1.0 and lecture_id:
        return "exact_section"
    if method in {"code+professor", "course_code+professor", "name+professor"} and lecture_id:
        return "professor_course"
    if lecture_id:
        return "course_only"
    if confidence is not None and confidence < 0.6:
        return "ambiguous"
    return "unresolvable"


def build_stats(db_path: Path, catalog: CatalogSource | None = None, now: str | None = None) -> dict:
    con = sqlite3.connect(db_path)
    index = CatalogIndex(catalog) if catalog is not None else None
    pages = con.execute(
        """SELECT f.lecture_key, p.sha256, p.n_reviews, p.avg_rating, f.course_name, f.professor, p.title_name, f.map_lecture_id,
                  f.map_method, f.map_confidence, p.count_multiple_of_20
           FROM files f JOIN pages p ON p.sha256 = f.sha256
           WHERE p.parse_status='ok' AND f.lecture_key IS NOT NULL
           GROUP BY f.lecture_key, p.sha256"""
    ).fetchall()
    best: dict[str, tuple] = {}
    snapshots: Counter = Counter()
    for row in pages:
        key = row[0]
        snapshots[key] += 1
        if key not in best or (row[2], row[1]) > (best[key][2], best[key][1]):  # most reviews, then sha for determinism
            best[key] = row
    out: dict[str, dict] = {}
    for key, (_, sha, _n, page_avg, fn_name, fn_prof, title, map_id, map_method, map_conf, mult20) in sorted(
        best.items()
    ):
        rows = con.execute(
            "SELECT rating, year, term, text, fingerprint FROM reviews WHERE page_sha256=?", (sha,)
        ).fetchall()
        # Older databases predate the column; fallback fingerprints keep the export safe and deterministic.
        unique_rows = []
        seen: set[str] = set()
        lecture_id = map_id or key.removeprefix("lec:")
        for r in rows:
            fp = r[4] or review_fingerprint(lecture_id, r[3] or "", None, r[1], r[2], r[0])
            if fp not in seen:
                seen.add(fp)
                unique_rows.append(r)
        rows = unique_rows
        ratings = [r[0] for r in rows if r[0] is not None]
        tags: Counter = Counter()
        cues: Counter = Counter()
        by_sem: dict[str, Counter] = defaultdict(Counter)  # tag/cue -> "YYYY-T" -> reviews mentioning it
        for r in rows:
            hits = tag_hits(r[3] or "")
            tags.update(hits)
            found = cue_hits(r[3] or "")
            cues.update(found)
            if r[1]:
                label = f"{r[1]}-{r[2]}"
                for name in [h for h in hits if h in SEMESTER_TOPICS] + found:
                    by_sem[name][label] += 1
        sems = sorted({(r[1], r[2]) for r in rows if r[1]}, key=lambda s: _semester_key(*s))
        cat = index.by_lecture.get(map_id) if (index and map_id) else None
        out[key] = {
            "catalog_lecture_id": map_id,
            "course_name": (cat or {}).get("name") or fn_name or title,
            "professor": (cat or {}).get("professor") or fn_prof,
            "review_count": len(rows),
            "mean_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "page_avg_rating": page_avg,
            "rating_histogram": {str(k): v for k, v in sorted(Counter(round(x) for x in ratings).items())},
            "first_semester": f"{sems[0][0]}-{sems[0][1]}" if sems else None,
            "latest_semester": f"{sems[-1][0]}-{sems[-1][1]}" if sems else None,
            "keyword_mentions": {t: tags[t] for t in TAGS if tags[t]},
            "cue_mentions": {c: cues[c] for c in CUES if cues[c]},
            "mentions_by_semester": {
                t: dict(sorted(by_sem[t].items())) for t in [*SEMESTER_TOPICS, *CUES] if by_sem[t]
            },
            "reviews_by_semester": dict(sorted(Counter(f"{r[1]}-{r[2]}" for r in rows if r[1]).items())),
            "keyword_mention_share": {t: round(tags[t] / len(rows), 3) for t in TAGS if tags[t] and rows},
            "low_sample": len(rows) < LOW_SAMPLE,
            "snapshots_seen": snapshots[key],
            "possibly_truncated": bool(mult20),
            "mapping_confidence": map_conf,
            "review_join_tier": _join_tier(map_method, map_conf, map_id),
            "completeness": "unverified",
        }
    con.close()
    return {
        "label": "rule-based",
        "generated_at": now or datetime.now(UTC).isoformat(timespec="seconds"),
        "method": {
            "canonical_page": "per lecture the snapshot with the most reviews",
            "mean_rating": "arithmetic mean of per-review star ratings (width% / 20)",
            "keyword_mentions": "count of reviews whose text matches the fixed regex of each tag; not sentiment",
            "low_sample_below": LOW_SAMPLE,
            "tag_rules": list(TAGS),
            "cue_rules": list(CUES),
        },
        "totals": {
            "lectures": len(out),
            "reviews": sum(v["review_count"] for v in out.values()),
            "low_sample_lectures": sum(v["low_sample"] for v in out.values()),
        },
        "lectures": out,
        "export_contains_raw_text": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="private_data")
    ap.add_argument("--catalog", help="subjects.csv (read-only), optional: fills catalog names")
    a = ap.parse_args(argv)
    out = Path(a.out)
    stats = build_stats(out / "reviews.db", SubjectsCsvCatalog(a.catalog) if a.catalog else None)
    (out / "review_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats["totals"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
