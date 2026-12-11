"""Step 5: assigned-vs-collected tracking -> private_data/manifest/progress.{json,md}.

Assigned = course lists under '<raw>/강의평/everytime 기준 강의/<n. college>/강의목록/*.txt'.
Collected = review files in reviews-manifest.json (collector filename grammar). Matching is by normalized
(course name, professor) exactly like the collector's job key. Completeness is never claimed: 'unverified'.
Ownership comes ONLY from the coordinator-provided role file '대학분류 수집 역할 분배.txt' (college level).
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from .reviews_lib import NO_PROF, clean_name, nfc, norm_key

LINE_RE = re.compile(
    r"^(\d+)\. (.+)\(([A-Z0-9]+-[0-9A-Z]+(?:, [A-Z0-9]+-[0-9A-Z]+)*)\) – (.+?)(?: \(분반 \d+개\))?\s*$"
)
ROLE_PERSON_RE = re.compile(r"^(\S+)\s*:\s*(.+)$")
LISTS_DIR = "everytime 기준 강의"


def parse_list_file(path: Path) -> list[dict]:
    jobs = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = LINE_RE.match(nfc(line.strip()))
        if m:
            idx, name, codes, prof = m.groups()
            jobs.append(
                {
                    "idx": int(idx),
                    "name": name.strip(),
                    "codes": codes.split(", "),
                    "prof": None if prof.strip() == NO_PROF else prof.strip(),
                }
            )
    return jobs


def parse_roles(path: Path) -> dict[int, str]:
    """college number -> assignee label, from the role file. Labels are A, B, ... in file order (names stay private)."""
    owner: dict[int, str] = {}
    if not path.exists():
        return owner
    label = None
    n = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = ROLE_PERSON_RE.match(line.strip())
        if m and "번" in m.group(2):
            label = chr(ord("A") + n)
            n += 1
            for num in re.findall(r"(\d+)번", m.group(2)):
                owner[int(num)] = label
    return owner


def job_key(name: str, prof: str | None) -> tuple[str, str]:
    return norm_key(clean_name(name)), norm_key(prof)


def build_progress(raw_root: Path, manifest: dict) -> dict:
    lists_root = Path(raw_root) / "강의평" / LISTS_DIR
    owners = parse_roles(lists_root / "대학분류 수집 역할 분배.txt")
    collected: dict[tuple, dict] = {}
    own: dict[int, set] = defaultdict(set)  # college_no -> keys collected in files filed under that college
    for e in manifest["files"]:
        fn = e["filename"]
        if fn.get("grammar") != "collector":
            continue
        k = job_key(fn["course_name"] or "", fn["professor"])
        c = collected.setdefault(k, {"nonempty": False, "files": 0})
        c["files"] += 1
        if fn.get("college_no") is not None and e["parse_status"] in ("ok", "no_reviews"):
            own[fn["college_no"]].add(k)
        c["nonempty"] = c["nonempty"] or e["parse_status"] == "ok" or e["parse_status"] == "no_reviews"
    colleges = []
    seen_assigned: set[tuple] = set()
    for cdir in sorted(
        (p for p in lists_root.iterdir() if p.is_dir()), key=lambda p: int(re.match(r"(\d+)\.", nfc(p.name)).group(1))
    ):
        num = int(re.match(r"(\d+)\.", nfc(cdir.name)).group(1))
        ldir = cdir / "강의목록"
        jobs: dict[tuple, dict] = {}
        lines = 0
        for f in sorted(ldir.glob("*.txt")) if ldir.is_dir() else []:
            for j in parse_list_file(f):
                lines += 1
                jobs.setdefault(job_key(j["name"], j["prof"]), j)
        keys = set(jobs)
        got = [k for k in keys if k in collected and collected[k]["nonempty"]]
        empty = [k for k in keys if k in collected and not collected[k]["nonempty"]]
        missing = [k for k in keys if k not in collected]
        in_own = len(keys & own.get(num, set()))
        colleges.append(
            {
                "college_no": num,
                "college": nfc(cdir.name).split(". ", 1)[1],
                "assignee": owners.get(num, "unknown"),
                "list_lines": lines,
                "assigned_unique_course_professor": len(keys),
                "collected_with_reviews": len(got),
                "collected_with_reviews_in_own_college_files": in_own,
                "collected_empty_or_notfound": len(empty),
                "not_collected": len(missing),
                "completeness": "unverified",
            }
        )
        seen_assigned |= keys
    by_assignee: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for c in colleges:
        a = by_assignee[c["assignee"]]
        for k in (
            "assigned_unique_course_professor",
            "collected_with_reviews",
            "collected_empty_or_notfound",
            "not_collected",
        ):
            a[k] += c[k]
        a["colleges"] = a.get("colleges", 0) + 1
    return {
        "role_file_found": bool(owners),
        "colleges": colleges,
        "by_assignee": {k: dict(v) for k, v in sorted(by_assignee.items())},
        "assigned_unique_total": len(seen_assigned),
        "collected_course_professor_total": len(collected),
        "collected_not_in_any_list": len(set(collected) - seen_assigned),
        "unattributed_files": sum(1 for e in manifest["files"] if e["source_kind"] == "dir"),
        "completeness": "unverified",
        "notes": [
            "empty_or_notfound: the collector writes an empty txt for both 'empty' and 'notfound'; they cannot be told apart from files",
            "'collected (anywhere)' counts a course-professor found in ANY collected file; the collector stores one job in every college folder that lists it",
            "ownership is college-level from the role file only; files in the unnamed folder have no owner information",
            "completeness is unverified: a review count that is a multiple of 20 may be truncated (collector heuristic)",
        ],
    }


def render_md(p: dict) -> str:
    rows = [
        "| # | college | assignee | list lines | assigned (course,prof) | collected w/ reviews (anywhere) | of which in own-college files | empty/notfound | not collected |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in p["colleges"]:
        rows.append(
            f"| {c['college_no']} | {c['college']} | {c['assignee']} | {c['list_lines']} | {c['assigned_unique_course_professor']} | "
            f"{c['collected_with_reviews']} | {c['collected_with_reviews_in_own_college_files']} | {c['collected_empty_or_notfound']} | {c['not_collected']} |"
        )
    asg = [
        "| assignee | colleges | assigned | collected | empty/notfound | not collected |",
        "|---|---|---|---|---|---|",
    ]
    for k, v in p["by_assignee"].items():
        asg.append(
            f"| {k} | {v['colleges']} | {v['assigned_unique_course_professor']} | {v['collected_with_reviews']} | {v['collected_empty_or_notfound']} | {v['not_collected']} |"
        )
    return (
        "# Review collection progress (private; completeness UNVERIFIED)\n\n"
        + "\n".join(asg)
        + "\n\n"
        + "\n".join(rows)
        + f"\n\nAssigned unique (course, professor) overall: {p['assigned_unique_total']}; collected keys: {p['collected_course_professor_total']}; "
        f"collected but in no list: {p['collected_not_in_any_list']}; unattributed (unnamed folder) files: {p['unattributed_files']}\n\n"
        + "\n".join(f"- {n}" for n in p["notes"])
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", required=True)
    ap.add_argument("--out", default="private_data")
    a = ap.parse_args(argv)
    out = Path(a.out)
    manifest = json.loads((out / "manifest" / "reviews-manifest.json").read_text(encoding="utf-8"))
    prog = build_progress(Path(a.raw_root), manifest)
    (out / "manifest" / "progress.json").write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "manifest" / "progress.md").write_text(render_md(prog), encoding="utf-8")
    print(
        json.dumps(
            {
                "by_assignee": prog["by_assignee"],
                "assigned_unique_total": prog["assigned_unique_total"],
                "collected": prog["collected_course_professor_total"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
