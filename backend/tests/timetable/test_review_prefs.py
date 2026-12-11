"""Review-aware recommendation (FR-F5-10 x FR-F5-03). Synthetic review stats only; no review text exists here."""

import json

import pytest

from app.features.reviews import service as reviews
from app.features.timetable import llm, review_prefs
from app.features.timetable.llm_conditions import interpret
from app.features.timetable.models import Course, SolverRequest
from app.features.timetable.solver import solve


def _lec(lid, n, mean, kw):
    return {
        "catalog_lecture_id": lid,
        "review_count": n,
        "mean_rating": mean,
        "keyword_mentions": kw,
        "keyword_mention_share": {k: round(v / n, 3) for k, v in kw.items()},
    }


@pytest.fixture()
def stats(tmp_path, monkeypatch):
    lectures = {
        "10": _lec("10", 40, 2.6, {"team_project": 24, "assignment": 20, "grade_strict": 8}),  # heavy
        "11": _lec("11", 30, 4.5, {"team_project": 1, "assignment": 2, "grade_generous": 9}),  # light
        "12": _lec("12", 2, 5.0, {}),  # too few reviews -> neutral
    }
    (tmp_path / "review_stats.json").write_text(json.dumps({"lectures": lectures}), encoding="utf-8")
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path))
    reviews.reset_cache()
    yield tmp_path
    reviews.reset_cache()


def _course(cid, lec, slot=(("MON", 1, 2),)):
    return Course(cid, f"X{cid}", f"과목{cid}", 3, "전공선택", slot, lecture_id=lec)


class FakeLLM:
    name = "fake-chat"
    embed_name = "fake-embed"

    def __init__(self, reply):
        self.reply = reply

    def chat_json(self, system, user):
        return self.reply

    def embed(self, texts):
        return [[1.0] for _ in texts]


@pytest.mark.parametrize(
    "text, key",
    [
        ("팀플 없는 수업으로", "no_team"),
        ("조별과제는 피하고 싶어", "no_team"),
        ("과제 적은 거", "light_assignment"),
        ("시험 부담 없는 과목", "light_exam"),
        ("발표 싫어요", "no_presentation"),
        ("꿀강 위주로", "generous_grade"),
        ("학점 잘 주는 수업", "generous_grade"),
        ("강의평 좋은 수업", "high_rating"),
        ("평점 높은 걸로", "high_rating"),
    ],
)
def test_rules_read_review_preferences(text, key):
    assert key in review_prefs.parse(text)


def test_plain_requests_have_no_review_preference():
    assert review_prefs.parse("금요일 공강, 인공지능 수업") == ()
    assert review_prefs.parse("팀플 많은 수업") == ()  # wanting more is not "fewer"


def test_llm_keys_need_their_subject_in_the_text():
    assert review_prefs.grounded(["no_team", "high_rating", "bogus"], "팀플은 싫어") == ("no_team",)
    assert review_prefs.grounded("no_team", "팀플") == ()


def test_fit_rewards_light_course_and_is_neutral_without_reviews(stats):
    keys = ("no_team", "light_assignment")
    assert review_prefs.fit(_course("a", "11"), keys) > 0
    assert review_prefs.fit(_course("b", "10"), keys) < 0
    assert review_prefs.fit(_course("c", "12"), keys) == 0
    assert review_prefs.fit(_course("d", None), keys) == 0
    assert review_prefs.fit(_course("a", "11"), ()) == 0
    assert review_prefs.fit(_course("a", "11"), ("high_rating",)) > review_prefs.fit(
        _course("b", "10"), ("high_rating",)
    )
    assert (
        review_prefs.fit(_course("a", "11"), ("generous_grade",))
        > 0
        > review_prefs.fit(_course("b", "10"), ("generous_grade",))
    )


def test_reason_and_plan_rating_quote_stats(stats):
    text = review_prefs.reason(_course("a", "11"), ("no_team", "high_rating"))
    assert text.startswith("후기 기준") and "팀플" in text and "별점 4.5" in text
    assert review_prefs.reason(_course("b", "10"), ("no_team",)) is None
    rating = review_prefs.plan_rating([_course("a", "11"), _course("b", "10"), _course("c", "12")])
    assert rating == "후기 평균 별점 3.5 (후기 있는 2과목)"
    assert review_prefs.plan_rating([_course("c", "12")]) is None


def test_note_says_when_stats_are_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path / "none"))
    reviews.reset_cache()
    assert "반영하지 못했어요" in review_prefs.note(("no_team",))
    assert review_prefs.note(()) is None


def test_solver_prefers_the_light_section_when_asked(stats):
    heavy, light = _course("h", "10"), _course("l", "11")  # same time slot: only one can be taken
    plain = solve([heavy, light], SolverRequest(min_credits=3, max_credits=3))
    asked = solve([heavy, light], SolverRequest(min_credits=3, max_credits=3, review_prefs=("no_team",)))
    assert asked[0].courses[0].course_id == "l"
    assert {p.courses[0].course_id for p in plain} == {"h", "l"}


def test_interpret_keeps_rule_prefs_without_llm():
    with llm.use_client(None):
        assert interpret("팀플 없는 수업").review_prefs == ("no_team",)


def test_interpret_drops_llm_prefs_the_text_does_not_mention():
    reply = {"reviewPrefs": ["no_team", "high_rating"], "interests": []}
    with llm.use_client(FakeLLM(reply)):
        got = interpret("조모임 없는 걸로 부탁해").review_prefs
    assert "no_team" in got and "high_rating" not in got
