"""GLS '개인별 수강/취득 과목 리스트' parsing (SDD 5.2.1). Synthetic rows only: no real transcript in git."""

from app.features.transcript import gls
from app.features.transcript.service import Service

# x positions follow the real GLS export (A4, pdfplumber words)
HEADER = [("전공", 45), ("이수구분", 80), ("년도", 118), ("학기", 144), ("학수번호", 207), ("영역", 302),
          ("학점", 347), ("성적(CL)", 371), ("대학원인정", 428), ("비고", 496), ("국제어", 539)]  # fmt: skip


def line(*cells):
    return [{"text": t, "x0": float(x)} for t, x in cells]


def row(cat, year, sem, code, name, area, credits, grade, extra=()):
    sem_cells = [("겨울학", 140)] if sem == "W" else [(sem, 140), ("학기", 148)]
    names = [(n, 197 + 30 * i) for i, n in enumerate(name.split(" "))]
    return line(("제1전공", 39), (cat, 88), (year, 118), *sem_cells, (code, 169), *names, (area, 290),
                (credits, 349), (grade, 371), *extra)  # fmt: skip


PAGE = [
    line(("개인별", 200), ("수강/취득", 249), ("과목", 319), ("리스트", 354)),
    line(("학번", 50), ("성명", 90)),
    line(("2099000000", 50), ("홍길동", 90)),  # header identity: must never be returned
    line(*HEADER),
    row("교양", "2021", "1", "GEDW002", "학술적글쓰기", "의사소통", "2.0", "B"),
    row("교양", "2025", "W", "GEDG007", "문예영어", "글로벌", "2.0", "A", [("국제어", 539)]),
    row("교양", "2024", "2", "GEDB028", "확률 및 통계", "인문사회과학/자연과학기반", "3.0", "A+"),
    line(
        ("교양", 110),
        ("-", 130),
        ("수강", 138),
        ("0.0", 166),
        ("취득학점:", 206),
        ("7.0", 248),
        ("합계:", 298),
        ("7.0", 322),
    ),
    row("전공", "2024", "1", "SWE2001", "시스템", "전공코어", "3.0", "A0"),
    line(("프로그램", 197)),  # wrapped 과목명 cell
    row("전공", "2026", "2", "SWE3002", "소프트웨어공학개론", "전공코어", "3.0", "수강*(2학기)"),
    row("전공", "2025", "1", "SWE3004", "운영체제", "전공코어", "3.0", "F"),
    line(
        ("전공", 110),
        ("-", 130),
        ("수강", 138),
        ("3.0", 166),
        ("취득학점:", 206),
        ("3.0", 248),
        ("합계:", 298),
        ("6.0", 322),
    ),
]


def test_columns_semesters_wrapped_name_and_grades():
    result = gls.parse_words([PAGE], known_codes={"GEDW002", "GEDG007", "GEDB028"})
    by_code = {r.course_code: r for r in result.rows}
    assert list(by_code) == ["GEDW002", "GEDG007", "GEDB028", "SWE2001"]
    assert by_code["GEDB028"].course_name == "확률 및 통계"  # name with spaces stays one cell
    assert by_code["GEDB028"].area == "인문사회과학/자연과학기반"
    assert by_code["SWE2001"].course_name == "시스템프로그램"  # wrapped line merged
    assert (by_code["SWE2001"].category, by_code["SWE2001"].area) == ("전공", "전공코어")
    assert by_code["GEDG007"].semester == "2025-W" and by_code["GEDW002"].semester == "2021-1"
    assert by_code["SWE2001"].needs_check and not by_code["GEDW002"].needs_check
    # '수강*' = this semester: counted, never completed; F is not acquired
    assert (result.in_progress, result.in_progress_credits, result.not_acquired) == (1, 3.0, 1)
    assert (result.reported_acquired, result.reported_in_progress) == (10.0, 3.0)
    assert result.credits_match is True


def test_credit_total_mismatch_is_reported():
    page = [r for r in PAGE if not (len(r) > 5 and r[5]["text"] == "GEDW002")]  # one row unreadable
    assert gls.parse_words([page]).credits_match is False


def test_not_a_gls_list_returns_none():
    assert gls.parse_words([[line(("hello", 10))]]) is None


def test_identity_and_grades_never_leave_the_parser():
    rows = gls.parse_words([PAGE]).rows
    dumped = repr(rows)
    assert "2099000000" not in dumped and "홍길동" not in dumped
    assert not any(g in dumped for g in ("A+", "'B'", "수강*"))


def test_pasted_gls_text_matches_pdf_columns(monkeypatch):
    text = "\n".join(" ".join(w["text"] for w in ln) for ln in PAGE)
    monkeypatch.setattr(Service, "_known", lambda self: {"GEDW002", "GEDG007", "GEDB028", "SWE2001"})
    out = Service().extract_text("u", text)
    assert [r.courseCode for r in out.rows] == ["GEDW002", "GEDG007", "GEDB028", "SWE2001"]
    assert out.inProgressCount == 1 and out.needsCheckCount == 0
    assert out.rows[3].area == "전공코어"
    # pasted text has no glyph positions: the wrapped name tail is dropped, credits still add up
    assert out.creditsMatch is True and out.rows[3].courseName == "시스템"
