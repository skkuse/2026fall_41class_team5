"""kingoinfo 강좌시간표 export -> catalog.db (synthetic rows only)."""

import json
import sqlite3
from pathlib import Path

from app.features.timetable import catalog_source
from app.features.timetable import ingest_kingoinfo as ik


def _export(tmp_path: Path) -> Path:
    major = [
        {"HAKSU_NO": "SWE2001", "BUNBAN": "41", "GWAMOK_NAME": "시스템프로그램", "HAKJUM": "3(3)", "PER_NAME": "교수A",
         "GYOSI_NAME": "화15:00-16:15【26312】,목16:30-17:45【26312】", "HAKWI_NAME": "학사",
         "ISU_NAME": "전공기반", "ISU_NAME2": "전공일반", "ISU_NAME3": "전공코어"},
        {"HAKSU_NO": "SWE2015", "BUNBAN": "41", "GWAMOK_NAME": "자료구조개론", "HAKJUM": "3(3)", "PER_NAME": "교수B",
         "GYOSI_NAME": "【모듈A】수09:00-10:15【85613】【1.5h(ON)+1.5h(OFF)】", "HAKWI_NAME": "학사",
         "ISU_NAME": "전공기반", "ISU_NAME2": "전공핵심", "ISU_NAME3": "전공심화"},
        {"HAKSU_NO": "SWE7001", "BUNBAN": "41", "GWAMOK_NAME": "대학원과목", "HAKJUM": "3(3)",
         "GYOSI_NAME": "월09:00-10:15", "HAKWI_NAME": "석사/박사", "ISU_NAME": "전공(대학원)"},
    ]  # fmt: skip
    ge = [
        {"HAKSU_NO": "GEDC010", "BUNBAN": "01", "GWAMOK_NAME": "성균논어", "HAKJUM": "2(2)", "ISU_NAME": "교양",
         "GYOSI_NAME": "목09:00-09:50【50411】,목10:00-10:50【50411】", "HAKWI_NAME": "학사"},
    ]  # fmt: skip
    data = {
        "term": "2026-2",
        "responses": [{"idx": 0, "kind": "major", "rows": major}, {"idx": 1, "kind": "ge_area", "rows": ge}],
    }
    src = tmp_path / "export.json"
    src.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return src


def test_blocks_keep_the_room_and_skip_tags():
    assert ik._blocks("【모듈A】수09:00-10:15【85613】【1.5h(ON)+1.5h(OFF)】,미지정") == [
        (2, "09:00", "10:15", "85613")
    ]
    assert ik._blocks("토21:00-21:45") == [(5, "21:00", "21:45", None)]
    assert ik._credit("2(2)") == 2.0 and ik._credit("") == 0.0


def test_build_loads_sections_departments_and_the_catalog_pool(tmp_path, monkeypatch):
    monkeypatch.setattr(ik, "DEPARTMENT_RESPONSES", {"소프트웨어학과": (0,)})
    review_map = tmp_path / "map.csv"
    review_map.write_text(
        "code,course_code,section,name,professor,lecture_id\nSWE2001-41,SWE2001,41,x,y,777\n", encoding="utf-8"
    )
    out = tmp_path / "catalog.db"
    stats = ik.build(_export(tmp_path), out, review_map)
    assert stats == {"sections": 3, "timeplaces": 5, "departments": 1, "department_links": 2, "review_joined": 1}
    con = sqlite3.connect(out)
    assert con.execute("SELECT type, lecture_id FROM sections WHERE subject_id='SWE2001-41'").fetchone() == (
        "전공코어",
        "777",
    )
    assert con.execute("SELECT DISTINCT source FROM sections").fetchall() == [("kingoinfo_2026-2",)]
    monkeypatch.setenv("CP_CATALOG_DB", str(out))
    pool = catalog_source.load_pool("소프트웨어학과")
    got = {c.code: c.category for c in pool.courses}
    assert got == {"SWE2001": "전공코어", "SWE2015": "전공심화", "GEDC010": "성균인성·리더십"}
    ge = next(c for c in pool.courses if c.code == "GEDC010")
    assert ge.times == (("THU", 540, 590), ("THU", 600, 650))  # 50-minute blocks kept as they are
    assert pool.irregular == 0 and catalog_source.real_source() == "real:kingoinfo_2026-2"
