import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.ingest.catalog_match import CatalogIndex, SubjectsCsvCatalog  # noqa: E402

ROWS = [
    {"lecture_id": "1", "code": "AAA1001-01", "course_code": "AAA1001", "professor": "갑", "name": "알고리즘"},
    {"lecture_id": "1", "code": "AAA1001-02", "course_code": "AAA1001", "professor": "갑", "name": "알고리즘"},
    {"lecture_id": "2", "code": "BBB2002-01", "course_code": "BBB2002", "professor": "을", "name": "데이터 베이스"},
    {"lecture_id": "3", "code": "CCC3003-01", "course_code": "CCC3003", "professor": "병", "name": "동명"},
    {"lecture_id": "4", "code": "CCC3004-01", "course_code": "CCC3004", "professor": "병", "name": "동명"},
    {"lecture_id": "", "code": "ZZZ0000-01", "course_code": "ZZZ0000", "professor": "정", "name": "무아이디"},
]


class Fake:
    def subjects(self):
        return ROWS


def idx():
    return CatalogIndex(Fake())


def test_lecture_id_first_and_professor_conflict_lowers_confidence():
    i = idx()
    r = i.match("1", None, None, None)
    assert (r.status, r.method, r.confidence) == ("mapped", "lecture_id", 1.0)
    r = i.match("1", None, "을", None)
    assert r.method == "lecture_id" and r.confidence == 0.5 and r.note


def test_code_prof_then_course_code_then_name():
    i = idx()
    assert i.match(None, ["AAA1001-01"], "갑", "x").method == "code+professor"
    assert i.match(None, ["AAA1001-09"], "갑", "x").method == "course_code+professor"
    r = i.match(None, ["QQQ1-01"], "을", "데이터베이스")
    assert r.method == "name+professor" and r.lecture_id == "2" and r.confidence == 0.6


def test_ambiguous_and_unmapped_are_not_guessed():
    i = idx()
    r = i.match(None, None, "병", "동명")
    assert r.status == "ambiguous" and r.candidates == ["3", "4"] and r.lecture_id is None
    assert i.match(None, None, "없음", "없는과목").status == "unmapped"
    assert i.match(None, ["AAA1001-01"], None, "알고리즘").status == "unmapped"  # no professor: never guess
    assert i.no_lecture_id == 1 and i.unique_lectures == 4


def test_csv_source_reads_bom(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("﻿lecture_id,code,professor,name\n9,A-01,갑,과목\n", encoding="utf-8")
    assert CatalogIndex(SubjectsCsvCatalog(p)).unique_lectures == 1
