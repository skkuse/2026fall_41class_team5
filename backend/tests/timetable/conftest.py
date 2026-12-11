import sqlite3

import pytest

SCHEMA = """
CREATE TABLE courses(course_code TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE sections(subject_id TEXT PRIMARY KEY, course_code TEXT NOT NULL, code TEXT, section TEXT, name TEXT, professor TEXT, credit REAL, lecture_id TEXT, source TEXT NOT NULL);
CREATE TABLE timeplaces(subject_id TEXT, seq TEXT, day INTEGER, day_name TEXT, start INTEGER, end INTEGER, start_time TEXT, end_time TEXT, place TEXT, source TEXT NOT NULL);
CREATE TABLE categories(category_id TEXT PRIMARY KEY, category_name TEXT, source TEXT NOT NULL);
CREATE TABLE category_subjects(category_id TEXT, subject_id TEXT, source TEXT NOT NULL, PRIMARY KEY(category_id, subject_id));
"""
# (subject_id, course_code, section, name, credit, [(day, start, end)], in_software_dept)
SECTIONS = [
    ("1", "TST1001", "01", "인공지능개론", 3, [(0, "09:00", "10:15"), (2, "09:00", "10:15")], True),
    ("2", "TST1002", "01", "자료구조", 3, [(1, "10:30", "11:45"), (3, "10:30", "11:45")], True),
    ("3", "TST1003", "01", "알고리즘", 3, [(0, "13:30", "14:45"), (2, "13:30", "14:45")], True),
    ("4", "TST1004", "01", "데이터베이스", 3, [(4, "09:00", "11:45")], True),  # multi-block -> periods 1..2
    (
        "5",
        "TST1005",
        "01",
        "야간특강",
        3,
        [(1, "18:00", "20:45")],
        True,
    ),  # evening: real time 18:00-20:45, periods 7..8
    ("6", "TST1006", "01", "짧은수업", 3, [(2, "09:00", "09:50")], True),  # 50-min: kept as 09:00-09:50, period 1
    ("7", "GETS001", "01", "글쓰기", 3, [(3, "15:00", "16:15"), (0, "15:00", "16:15")], False),
    (
        "8",
        "GETS002",
        "01",
        "토요수업",
        2,
        [(5, "09:00", "10:15")],
        False,
    ),  # Saturday -> excluded (API days are Mon-Fri)
]


@pytest.fixture()
def tiny_catalog(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    src = "fixture"
    con.execute("INSERT INTO categories VALUES ('c1','소프트웨어학과',?)", (src,))
    for sid, code, sec, name, credit, blocks, dept in SECTIONS:
        con.execute("INSERT OR IGNORE INTO courses VALUES (?,?,?)", (code, name, src))
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, code, f"{code}-{sec}", sec, name, "교수A", credit, None, src),
        )
        for seq, (day, start, end) in enumerate(blocks, 1):
            con.execute(
                "INSERT INTO timeplaces VALUES (?,?,?,?,?,?,?,?,?,?)",
                (sid, str(seq), day, "x", 0, 0, start, end, "12345", src),
            )
        if dept:
            con.execute("INSERT INTO category_subjects VALUES ('c1',?,?)", (sid, src))
    con.commit()
    con.close()
    monkeypatch.setenv("CP_CATALOG_DB", str(path))
    return path


@pytest.fixture()
def no_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "missing.db"))
