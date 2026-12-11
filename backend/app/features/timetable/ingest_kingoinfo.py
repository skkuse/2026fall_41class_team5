"""Build private_data/catalog.db from the public SKKU course timetable (kingoinfo 강좌시간표).

Input: one JSON export of the timetable pages' own responses, captured in the browser while clicking
through 학사-전공과목 (one query per 학과) and 전체과목 검색 (GED*/DAS* 학수번호 prefixes):
{"term": "2026-2", "responses": [{"idx": n, "kind": "major"|"ge_area"|"search", "rows": [{...}]}]}

The export keeps only timetable fields (no student data). Both the export and the DB stay in
private_data/ (gitignored). Major responses carry no department name, so DEPARTMENT_RESPONSES maps
each graduation-rule department to the capture positions (`idx`) of its own 학과 query.

Run from backend/: python -m app.features.timetable.ingest_kingoinfo --src <export.json> --out <catalog.db>
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from pathlib import Path

SOURCE = "kingoinfo_2026-2"
_DAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
_DAY_NAMES = {0: "MON", 1: "TUE", 2: "WED", 3: "THU", 4: "FRI", 5: "SAT", 6: "SUN"}
# '【모듈A】수09:00-10:15【85613】【1.5h(ON)+1.5h(OFF)】': optional tags, then the room as the first trailing tag
_BLOCK = re.compile(r"^(?:【[^】]*】)*([월화수목금토일])(\d\d:\d\d)-(\d\d:\d\d)((?:【[^】]*】)*)$")

# Capture order of kingoinfo_2026-2.json (학사-전공과목, 2026학년도 2학기). Several queries of one
# 학부 (트랙·세부전공) map to the same department; queries of 연계전공/융합트랙/계열 are left out.
DEPARTMENT_RESPONSES: dict[str, tuple[int, ...]] = {
    "경영학과": (0,),
    "글로벌경영학과": (1, 127),
    "경제학과": (3,),
    "글로벌경제학과": (5,),
    "통계학과": (6,),
    "건설환경공학부": (8, 9, 10, 17, 21),
    "건축학과": (11,),
    "화학공학부": (12, 22, 23, 24),
    "기계공학부": (14,),
    "나노공학과": (15,),
    "시스템경영공학과": (18,),
    "신소재공학부": (19,),
    "양자정보공학과": (20,),
    "독어독문학과": (28,),
    "러시아어문학과": (29,),
    "문헌정보학과": (30,),
    "사학과": (33,),
    "영어영문학과": (35,),
    "중어중문학과": (40,),
    "철학과": (41,),
    "프랑스어문학과": (42,),
    "국어국문학과": (43,),
    "한문학과": (44,),
    "교육학과": (49,),
    "수학교육과": (50,),
    "컴퓨터교육과": (51,),
    "한문교육과": (52,),
    "글로벌리더학부": (54,),
    "미디어커뮤니케이션학과": (55,),
    "사회복지학과": (57,),
    "사회학과": (58,),
    "소비자학과": (59,),
    "심리학과": (60,),
    "아동·청소년학과": (61,),
    "정치외교학과": (63,),
    "행정학과": (64,),
    "디자인학과": (66,),
    "무용학과": (67,),
    "미술학과": (68,),
    "연기예술학과": (69,),
    "영상학과": (70,),
    "의상학과": (71,),
    "유학.동양학과": (72,),
    "응용AI융합학부 산업인공지능전공": (73, 76, 79),
    "응용AI융합학부 AI융합운영전공": (73, 76, 79),
    "글로벌바이오메디컬공학과": (74,),
    "에너지학과": (75, 78),
    "배터리학과": (77,),
    "바이오메카트로닉스학과": (80,),
    "식품생명공학과": (81, 82),
    "융합생명공학과": (83, 84),
    "소프트웨어학과": (87,),
    "글로벌융합학부 데이터사이언스융합전공": (89,),
    "글로벌융합학부 인공지능융합전공": (93,),
    "지능형소프트웨어학과": (94,),
    "글로벌융합학부 컬처앤테크놀로지융합전공": (95,),
    "스포츠과학과": (98,),
    "바이오신약·규제과학과": (99,),
    "약학과": (100, 101),
    "의예과": (102,),
    "물리학과": (104,),
    "생명과학과": (106,),
    "수학과": (107,),
    "화학과": (108,),
    "반도체시스템공학과": (112,),
    "반도체융합공학과": (113,),
    "소재부품융합공학과": (114,),
    "전자전기공학부": (116,),
}


def _credit(text: str | None) -> float:
    m = re.match(r"\s*(\d+(?:\.\d+)?)", text or "")
    return float(m.group(1)) if m else 0.0


def _blocks(text: str | None) -> list[tuple[int, str, str, str | None]]:
    out = []
    for part in (text or "").split(","):
        m = _BLOCK.match(part.strip())
        if m:
            tags = re.findall(r"【([^】]*)】", m.group(4))
            out.append((_DAYS[m.group(1)], m.group(2), m.group(3), tags[0] if tags else None))
    return out


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _review_map(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {
            r["code"].strip(): r["lecture_id"].strip()
            for r in csv.DictReader(f)
            if r.get("code") and r.get("lecture_id")
        }


def build(src: Path, out: Path, review_map: Path | None = None) -> dict[str, int]:
    data = json.loads(Path(src).read_text(encoding="utf-8"))
    by_idx = {r["idx"]: r for r in data["responses"]}
    lectures = _review_map(review_map) if review_map else {}
    sections: dict[str, dict] = {}
    for resp in data["responses"]:
        for row in resp["rows"]:
            code, bunban = row.get("HAKSU_NO"), row.get("BUNBAN")
            if not code or not bunban or "학사" not in (row.get("HAKWI_NAME") or "학사"):
                continue
            sid = f"{code}-{bunban}"
            kind = row.get("ISU_NAME3") or row.get("ISU_NAME2") or row.get("ISU_NAME")
            if row.get("ISU_NAME") in ("교양", "DS"):
                kind = row["ISU_NAME"]
            sections.setdefault(sid, {**row, "_type": kind})
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)
    con.executescript("""
      CREATE TABLE courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
      CREATE TABLE sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT,
        professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL, type TEXT, target TEXT);
      CREATE TABLE timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER,
        start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
      CREATE TABLE categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
      CREATE TABLE category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL,
        PRIMARY KEY(category_id, subject_id));
    """)
    blocks = joined = 0
    for sid, r in sections.items():
        code = r["HAKSU_NO"]
        con.execute("INSERT OR IGNORE INTO courses VALUES (?,?,?)", (code, r.get("GWAMOK_NAME") or code, SOURCE))
        lecture_id = lectures.get(sid)
        joined += lecture_id is not None
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (sid, code, sid, r["BUNBAN"], r.get("GWAMOK_NAME"), r.get("PER_NAME"), _credit(r.get("HAKJUM")),
             lecture_id, SOURCE, r["_type"], r.get("GRADE_NAME")),
        )  # fmt: skip
        for seq, (day, start, end, place) in enumerate(_blocks(r.get("GYOSI_NAME"))):
            blocks += 1
            con.execute(
                "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
                (sid, str(seq), day, _DAY_NAMES[day], _minutes(start), _minutes(end), start, end, place, SOURCE),
            )
    linked = 0
    for n, (dept, idxs) in enumerate(sorted(DEPARTMENT_RESPONSES.items())):
        cid = f"dept-{n:03d}"
        con.execute("INSERT INTO categories VALUES (?,?,?)", (cid, dept, SOURCE))
        ids = {f"{row['HAKSU_NO']}-{row['BUNBAN']}" for i in idxs if i in by_idx for row in by_idx[i]["rows"]}
        ids &= sections.keys()
        linked += len(ids)
        con.executemany("INSERT INTO category_subjects VALUES (?,?,?)", [(cid, s, SOURCE) for s in sorted(ids)])
    con.commit()
    con.close()
    return {"sections": len(sections), "timeplaces": blocks, "departments": len(DEPARTMENT_RESPONSES),
            "department_links": linked, "review_joined": joined}  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--src", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--review-map", type=Path)
    a = p.parse_args()
    print(json.dumps(build(a.src, a.out, a.review_map), ensure_ascii=False))


if __name__ == "__main__":
    main()
