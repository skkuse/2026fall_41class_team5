import hashlib
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.ingest import ingest_reviews, review_progress, review_stats  # noqa: E402
from tools.ingest.reviews_lib import review_fingerprint  # noqa: E402

from .fixtures_reviews import SAMPLE_REVIEWS, page_html, zip_bytes  # noqa: E402

CATALOG = [
    {"lecture_id": "111", "code": "AAA1001-01", "course_code": "AAA1001", "professor": "갑", "name": "알고리즘"},
    {"lecture_id": "222", "code": "BBB2002-01", "course_code": "BBB2002", "professor": "을", "name": "데이터베이스"},
    {"lecture_id": "333", "code": "CCC3003-01", "course_code": "CCC3003", "professor": "병", "name": "미수집"},
]


class FakeCatalog:
    def subjects(self):
        return CATALOG


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def build_raw(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    rev = raw / "강의평"
    lists = rev / "everytime 기준 강의"
    (lists / "9. 테스트대학" / "강의목록").mkdir(parents=True)
    (lists / "9. 테스트대학" / "강의목록" / "9-1_테스트대학_학과.txt").write_text(
        "테스트대학 - 학과 강의목록\n\n1. 알고리즘(AAA1001-01) – 갑 (분반 1개)\n2. 데이터베이스(BBB2002-01) – 을\n3. 미수집(CCC3003-01) – 병\n",
        encoding="utf-8",
    )
    (lists / "대학분류 수집 역할 분배.txt").write_text("가나다 : 9번\n- 9. 테스트대학 (3)\n", encoding="utf-8")
    html = page_html("111", "알고리즘", "3.50", SAMPLE_REVIEWS).encode()
    d = "9. 테스트대학/9-1_테스트대학_학과/"
    entries = {
        d + "9-1-1_테스트대학_학과_알고리즘_AAA1001-01_갑.txt": html,
        d + "9-1-2_테스트대학_학과_데이터베이스_BBB2002-01_을.txt": b"",
        d + "9-1-3_테스트대학_학과_알고리즘_AAA1001-01_갑.txt": html,  # duplicate content
        "9. 테스트대학/9-1_테스트대학_학과.txt": b"1. x(AAA1001-01) - y\n",
        "__MACOSX/._junk": b"j",
    }
    rev.mkdir(exist_ok=True)
    (rev / "9. 테스트대학.zip").write_bytes(zip_bytes(entries))
    (rev / "evil.zip").write_bytes(zip_bytes({"../evil.txt": b"x"}))
    (rev / "이름미지정_강의평").mkdir()
    (rev / "이름미지정_강의평" / "ET_222_1.txt").write_text(
        page_html("222", "데이터베이스", "4.00", SAMPLE_REVIEWS[:1]), encoding="utf-8"
    )
    return raw


def test_full_pipeline_is_safe_idempotent_and_honest(tmp_path):
    raw = build_raw(tmp_path)
    before = tree_hash(raw)
    out = tmp_path / "private_data"
    s1 = ingest_reviews.run(raw, out, FakeCatalog(), now="t0")
    assert tree_hash(raw) == before  # raw data never modified
    assert not (tmp_path / "evil.txt").exists() and not (raw / "evil.txt").exists()
    assert s1["files_total"] == 5 and s1["duplicate_files"] == 1
    assert s1["parse_status_files"] == {"ok": 3, "empty_file": 1, "non_html": 1}
    assert s1["mapping_status_files"] == {"mapped": 4, "not_applicable": 1}
    assert s1["completeness"] == "unverified"
    assert s1["inventory_totals"]["txt_files"] == 5
    man = json.loads((out / "manifest" / "reviews-manifest.json").read_text(encoding="utf-8"))
    for e in man["files"]:
        assert (out / e["normalized_path"]).exists() and ".." not in e["normalized_path"]
    methods = {e["mapping"]["method"] for e in man["files"] if e["mapping"]["status"] == "mapped"}
    assert methods == {"lecture_id", "code+professor"}
    assert ingest_reviews.build_inventory(raw, out)["summary"]["rejected_zips"] == ["evil.zip"]

    con = sqlite3.connect(out / "reviews.db")
    n_reviews = con.execute("select count(*) from reviews").fetchone()[0]
    assert n_reviews == 3  # 2 (page 111, counted once) + 1 (page 222)
    s2 = ingest_reviews.run(raw, out, FakeCatalog(), now="t1")
    assert con.execute("select count(*) from reviews").fetchone()[0] == n_reviews  # idempotent
    assert s2 == s1

    prog = review_progress.build_progress(
        raw, json.loads((out / "manifest" / "reviews-manifest.json").read_text(encoding="utf-8"))
    )
    c = prog["colleges"][0]
    assert (
        c["assigned_unique_course_professor"],
        c["collected_with_reviews"],
        c["collected_empty_or_notfound"],
        c["not_collected"],
    ) == (3, 1, 1, 1)
    assert c["assignee"] == "A" and prog["completeness"] == "unverified"

    stats = review_stats.build_stats(out / "reviews.db", FakeCatalog(), now="t")
    assert stats["label"] == "rule-based" and stats["totals"]["lectures"] == 2
    blob = json.dumps(stats, ensure_ascii=False)
    assert "과제 많음" not in blob and "시험 어려움" not in blob  # no raw text in the export
    lec = stats["lectures"]["lec:111"]
    assert lec["review_count"] == 2 and lec["mean_rating"] == 4.0 and lec["low_sample"] is True
    assert lec["keyword_mentions"]["assignment"] == 1 and lec["keyword_mentions"]["team_project"] == 1


def test_review_fingerprint_deduplicates_same_record_with_different_page_bytes(tmp_path):
    raw = build_raw(tmp_path)
    rev = raw / "강의평" / "이름미지정_강의평"
    rev.joinpath("ET_111_2.txt").write_text(page_html("111", "알고리즘", "3.50", SAMPLE_REVIEWS[:1]), encoding="utf-8")
    assert review_fingerprint("111", "  같은   후기\n", "24년 1학기 작성", 2024, "1", 5.0) == review_fingerprint(
        "111", "같은 후기", "24년 1학기 작성", 2024, "1", 5.0
    )
    out = tmp_path / "private_data"
    ingest_reviews.run(raw, out, FakeCatalog(), now="t0")
    con = sqlite3.connect(out / "reviews.db")
    assert con.execute("select count(*) from reviews").fetchone()[0] == 3
    assert con.execute("select count(distinct fingerprint) from reviews").fetchone()[0] == 3
