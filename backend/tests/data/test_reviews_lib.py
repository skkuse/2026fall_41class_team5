import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.ingest import reviews_lib as L  # noqa: E402

from .fixtures_reviews import SAMPLE_REVIEWS, page_html, zip_bytes  # noqa: E402


def test_parse_page_structure():
    p = L.parse_review_html(page_html(reviews=SAMPLE_REVIEWS))
    assert p.lecture_id == "111"
    assert p.title_name == "테스트과목"
    assert p.avg_rating == 4.0
    assert [r.rating for r in p.reviews] == [5.0, 3.0]
    assert p.reviews[0].year == 2024 and p.reviews[0].term == "1"
    assert p.reviews[0].upvotes == 3 and p.reviews[1].upvotes is None
    assert p.reviews[0].text == "과제 많음\n시험 어려움"
    assert L.classify_parse(10, "<html>", p) == "ok"


def test_empty_and_no_reviews_and_garbage():
    assert L.classify_parse(0, "", None) == "empty_file"
    p = L.parse_review_html(page_html(reviews=[]))
    assert p.reviews == [] and L.classify_parse(5, "<html>", p) == "no_reviews"
    g = L.parse_review_html("<html><body>hello</body></html>")
    assert L.classify_parse(5, "<html>", g) == "parse_fail"
    assert L.classify_parse(20, "1. 과목(ABC1001-01) – 교수", None) == "non_html"


def test_filename_grammar_collector_and_et():
    f = L.parse_filename(
        "13-3-8_소프트웨어대학_융합소프트웨어연계전공-SW융합_아이디어_분석_ABC1001-01,ABC1001-02_김교수"
    )
    assert f["grammar"] == "collector" and f["college_no"] == 13 and f["line_no"] == 8
    assert f["course_name"] == "분석" and f["codes"] == ["ABC1001-01", "ABC1001-02"]
    assert f["department"].endswith("아이디어") and f["professor"] == "김교수"
    e = L.parse_filename("ET_123_999")
    assert e["grammar"] == "everytime-id" and e["lecture_id_fn"] == "123" and e["professor"] is None
    assert L.parse_filename("ET_77")["lecture_id_fn"] == "77"
    assert L.parse_filename("1-1-1_교양_학과_과목_ABC1001-01_교수미지정")["professor"] is None
    assert L.parse_filename("random")["grammar"] == "unknown"
    nop = L.parse_filename("1-1-1_교양_학과_과목_ABC1001-01_(교수 미지정)")
    assert nop["professor"] is None


def test_zip_audit_rejects_traversal_absolute_and_bomb():
    ok = zipfile.ZipFile(io.BytesIO(zip_bytes({"a/b.txt": b"hi", "__MACOSX/._x": b"j"})))
    r = L.audit_zip(ok)
    assert r.safe and r.files == 1 and r.junk == 1
    for bad in ("../evil.txt", "/abs.txt", "a/../../b.txt"):
        z = zipfile.ZipFile(io.BytesIO(zip_bytes({bad: b"x"})))
        assert not L.audit_zip(z).safe, bad
    bomb = zipfile.ZipFile(io.BytesIO(zip_bytes({"big.txt": b"0" * 5_000_000})))
    rep = L.audit_zip(bomb)
    assert not rep.safe and any("ratio" in i for i in rep.issues)


def test_norm_key_and_clean_name():
    assert L.clean_name("A·B/C:D") == "A.B.C.D"
    assert L.norm_key("소프트웨어 공학(개론)") == L.norm_key("소프트웨어공학개론")
