"""AI review summaries (FR-F5-10, SDD 5.2.6): offline batch with a fake LLM, verification, and the app preferring
a verified up-to-date AI entry over the rule-based summary. Synthetic reviews only."""

import json
import sqlite3

import pytest

from app.features.reviews import service as reviews
from app.features.reviews.summarizer import build, verify_summary
from app.features.timetable import llm

GOOD = {
    "summary": "실습 위주라 직접 만들어 보며 배우기 좋다는 평이 많아요.",
    "pros": ["실습이 알차요"],
    "cons": ["과제가 매주 있어요"],
    "workload": "주간 과제가 있어 보통 이상",
    "tone": "positive",
}
REVIEWS_1 = [
    "교수님이 정말 친절하시고 실습이 많아서 좋았습니다 강추합니다",
    "매주 과제가 나오지만 배우는 게 많아요",
    "시험은 평이했고 학점도 괜찮게 주셨어요",
]


class FakeLLM:
    name = "fake-chat"

    def __init__(self, reply):
        self.reply = reply
        self.chats = 0

    def chat_json(self, system, user):
        self.chats += 1
        assert "reviews" in json.loads(user)
        return self.reply

    def embed(self, texts):
        return None


def _stat(lid, n, mean):
    return {
        "catalog_lecture_id": lid,
        "course_name": "X",
        "review_count": n,
        "mean_rating": mean,
        "keyword_mentions": {},
    }


@pytest.fixture()
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    con = sqlite3.connect(tmp_path / "reviews.db")
    con.executescript(
        """CREATE TABLE pages(sha256 TEXT PRIMARY KEY, parse_status TEXT, n_reviews INTEGER);
           CREATE TABLE files(origin TEXT, sha256 TEXT, lecture_key TEXT);
           CREATE TABLE reviews(page_sha256 TEXT, idx INTEGER, text TEXT, fingerprint TEXT);"""
    )
    pages = {"lec:1": ("s1", REVIEWS_1), "lec:2": ("s2", ["별로였어요", "그냥 그래요"])}
    for key, (sha, texts) in pages.items():
        con.execute("INSERT INTO pages VALUES (?, 'ok', ?)", (sha, len(texts)))
        con.execute("INSERT INTO files VALUES (?, ?, ?)", (f"{key}.html", sha, key))
        con.executemany(
            "INSERT INTO reviews VALUES (?,?,?,?)", [(sha, i, t, f"{sha}-{i}") for i, t in enumerate(texts)]
        )
    con.commit()
    con.close()
    stats = {"lec:1": _stat("1", 3, 4.5), "lec:2": _stat("2", 2, 2.0)}
    (tmp_path / "review_stats.json").write_text(json.dumps({"lectures": stats}), encoding="utf-8")
    reviews.reset_cache()
    yield tmp_path
    reviews.reset_cache()


def run(path, client, **kw):
    with llm.use_client(client):
        return build(path / "reviews.db", path / "review_stats.json", path / "review_summaries.json", **kw)


def test_verify_accepts_paraphrase_and_rejects_bad_output():
    stats = {"mean_rating": 4.5}
    assert verify_summary(GOOD, stats, REVIEWS_1)[0] is not None
    copied = {**GOOD, "summary": "교수님이 정말 친절하시고 실습이 많아서 좋았어요"}
    assert verify_summary(copied, stats, REVIEWS_1)[1] == ["verbatim"]
    assert verify_summary({**GOOD, "tone": "negative"}, stats, REVIEWS_1)[1] == ["contradicts_rating"]
    assert verify_summary({**GOOD, "tone": "positive"}, {"mean_rating": 2.1}, REVIEWS_1)[1] == ["contradicts_rating"]
    assert "contact" in verify_summary({**GOOD, "workload": "문의 010-1234-5678"}, stats, REVIEWS_1)[1]
    assert verify_summary({**GOOD, "pros": "x"}, stats, REVIEWS_1)[1] == ["pros"]
    assert verify_summary({**GOOD, "summary": "가" * 121}, stats, REVIEWS_1)[1] == ["summary"]
    assert verify_summary("not json", stats, REVIEWS_1)[1] == ["schema"]


def test_verify_drops_private_remarks_about_the_instructor():
    stats = {"mean_rating": 4.2}
    out, reasons = verify_summary({**GOOD, "cons": ["교수님 건강이 좋지 않아요.", "과제가 많아요"]}, stats, REVIEWS_1)
    assert reasons == [] and out["cons"] == ["과제가 많아요"]
    assert verify_summary({**GOOD, "summary": "교수님이 아프셔서 휴강이 잦아요."}, stats, REVIEWS_1)[1] == ["personal"]
    assert verify_summary({**GOOD, "pros": ["운동과 건강 수업이라 힐링돼요"]}, stats, REVIEWS_1)[0]["pros"]


def test_batch_summarizes_eligible_lectures_without_storing_review_text(data):
    fake = FakeLLM(GOOD)
    counts = run(data, fake)
    assert counts["eligible"] == 1 and counts["summarized"] == 1 and fake.chats == 1  # lec:2 has < 3 reviews
    out = (data / "review_summaries.json").read_text(encoding="utf-8")
    assert all(r not in out for r in REVIEWS_1)
    saved = json.loads(out)
    assert saved["model"] == "fake-chat" and saved["lectures"]["1"]["review_count"] == 3
    again = run(data, fake)  # unchanged review count + same model -> no new call
    assert again["skipped_unchanged"] == 1 and fake.chats == 1


def test_batch_rejects_unverified_output_and_respects_dry_run_and_limit(data):
    bad = FakeLLM({**GOOD, "tone": "negative"})
    assert run(data, bad)["rejected"] == 1
    assert json.loads((data / "review_summaries.json").read_text(encoding="utf-8"))["lectures"] == {}
    idle = FakeLLM(GOOD)
    assert run(data, idle, dry_run=True)["eligible"] == 1 and idle.chats == 0
    assert run(data, idle, limit=0)["summarized"] == 0 and idle.chats == 0


def test_app_prefers_verified_ai_summary_and_falls_back_when_stale(data):
    run(data, FakeLLM(GOOD))
    reviews.reset_cache()
    s = reviews.summarize("1")
    assert s is not None and s.summary.startswith(reviews.AI_PREFIX) and s.pros == ["실습이 알차요"]
    stats = json.loads((data / "review_stats.json").read_text(encoding="utf-8"))
    stats["lectures"]["lec:1"]["review_count"] = 4  # new reviews since the batch ran
    (data / "review_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    reviews.reset_cache()
    stale = reviews.summarize("1")
    assert stale is not None and "규칙 기반" in stale.summary


def test_app_drops_ai_summary_that_contradicts_current_rating(data):
    run(data, FakeLLM(GOOD))
    stats = json.loads((data / "review_stats.json").read_text(encoding="utf-8"))
    stats["lectures"]["lec:1"]["mean_rating"] = 2.0
    (data / "review_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    reviews.reset_cache()
    s = reviews.summarize("1")
    assert s is not None and not s.summary.startswith(reviews.AI_PREFIX)
