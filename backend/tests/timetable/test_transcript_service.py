import zlib

import pytest

from app.contracts import profile as P
from app.errors import ApiError
from app.features.memory import db
from app.features.transcript.service import Service


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_DB", str(tmp_path / "x.sqlite"))
    db.reset()
    yield
    db.reset()


TEXT = """2026-1
TST1001 인공지능개론 3 전공일반
ZZZ999 미등록과목 2 교양
2026-2
TST1002 자료구조 3 전공일반 수강중
"""


def pdf_bytes(lines, compress=False):
    ops = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({line}) Tj 0 -14 Td" for line in lines) + " ET"
    stream = ops.encode()
    flt = b""
    if compress:
        stream, flt = zlib.compress(stream), b" /Filter /FlateDecode"
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(stream)).encode()
        + flt
        + b" >>\nstream\n"
        + stream
        + b"\nendstream\nendobj\n%%EOF"
    )


def test_text_extraction_flags_unknown_and_counts_in_progress(tiny_catalog):
    out = Service().extract_text("u", TEXT)
    assert [(r.courseCode, r.needsCheck, r.semester) for r in out.rows] == [
        ("TST1001", False, "2026-1"),
        ("ZZZ999", True, "2026-1"),
    ]
    assert out.needsCheckCount == 1 and out.inProgressCount == 1


@pytest.mark.parametrize("compress", [False, True])
def test_pdf_extraction_text_pdf(tiny_catalog, compress):
    data = pdf_bytes(["2026-1", "TST1001 AI 3 Major", "QQQ111 Unknown 2 Elective"], compress)
    out = Service().extract_pdf("u", data)
    assert [(r.courseCode, r.needsCheck) for r in out.rows] == [("TST1001", False), ("QQQ111", True)]


def test_pdf_rejects_non_pdf_and_empty_text(tiny_catalog):
    with pytest.raises(ApiError) as e:
        Service().extract_pdf("u", b"hello")
    assert e.value.status == 415
    with pytest.raises(ApiError) as e2:
        Service().extract_pdf("u", pdf_bytes([]))
    assert e2.value.status == 422


def test_pdf_parser_falls_back_when_pdfplumber_rejects_fixture(tiny_catalog, monkeypatch):
    class BrokenPdfplumber:
        @staticmethod
        def open(_stream):
            raise RuntimeError("fixture is too small for pdfplumber")

    monkeypatch.setitem(__import__("sys").modules, "pdfplumber", BrokenPdfplumber)
    out = Service().extract_pdf("u", pdf_bytes(["2026-1", "TST1001 AI 3 Major"]))
    assert out.rows[0].courseCode == "TST1001"


def test_search_uses_catalog_then_falls_back_to_seed(tiny_catalog, monkeypatch, tmp_path):
    assert [c.courseCode for c in Service().search_courses("u", "자료").courses] == ["TST1002"]
    assert Service().search_courses("u", "  ").courses == []
    monkeypatch.setenv("CP_CATALOG_DB", str(tmp_path / "none.db"))
    assert [c.courseCode for c in Service().search_courses("u", "swe3002").courses] == ["SWE3002"]


def row(code, semester="2026-1"):
    return P.CompletedCourseIn(
        courseCode=code, courseName="n", credits=3, category="전공", area="전공", semester=semester, source="text"
    )


def test_completed_courses_persist_per_user_and_reject_duplicates():
    s = Service()
    s.save_completed("a", P.CompletedCourseSaveRequest(courses=[row("X1"), row("X2")]))
    db.reset()  # simulate restart (file DB)
    assert [c.courseCode for c in Service().list_completed("a").courses] == ["X1", "X2"]
    assert Service().list_completed("b").courses == []
    with pytest.raises(ApiError) as e:
        s.save_completed("a", P.CompletedCourseSaveRequest(courses=[row("X1"), row("X1")]))
    assert e.value.status == 409
    assert len(Service().list_completed("a").courses) == 2  # failed save changed nothing
