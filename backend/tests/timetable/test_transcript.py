from app.features.transcript.parser import parse_text


def test_transcript_parser_extracts_rows_and_marks_unknown_course():
    text = """2026-1
SWE2015 자료구조개론 3 전공필수
ZZZ999 미등록과목 2 교양선택
"""
    rows = parse_text(text, known_codes={"SWE2015"})
    assert rows[0].course_code == "SWE2015"
    assert rows[0].credits == 3
    assert rows[0].semester == "2026-1"
    assert rows[0].needs_check is False
    assert rows[1].needs_check is True
