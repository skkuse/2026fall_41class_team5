"""Review Q&A: counts come from stats, scope rules hold, ambiguity asks, no verdict from silence."""

from app.features.chat.flows import review_qa as rq
from app.features.timetable import review_topics


def _row(**kw):
    base = {
        "review_count": 30, "first_semester": "2023-2", "latest_semester": "2025-2",
        "keyword_mentions": {"exam": 14, "assignment": 8},
        "cue_mentions": {"assignment_many": 2, "exam_essay": 3},
        "mentions_by_semester": {"exam": {"2024-2": 5}}, "reviews_by_semester": {"2024-2": 10},
        "rating_histogram": {},
    }  # fmt: skip
    return {**base, **kw}


def test_topic_counts_and_not_mentioned():
    ex = review_topics.topic(_row(), "exam")
    assert ex["status"] == "evidence" and ex["mentioned"] == 14
    assert ex["facts"][0]["label"] == "서술형" and ex["bySemester"][0]["semester"] == "2024-2"
    team = review_topics.topic(_row(), "team_project")
    assert team["status"] == "not_mentioned" and team["mentioned"] == 0


def test_caveats_low_sample_and_old():
    row = _row(review_count=3, latest_semester="2023-2")
    text = " ".join(review_topics.caveats(row, [review_topics.topic(row, "exam")]))
    assert "5건 미만" in text and "이후 학기 후기가 없어" in text


def test_particle():
    assert rq._eul("시험") == "시험을" and rq._eul("과제") == "과제를"


def test_conclusion_never_says_absent():
    t = review_topics.topic(_row(keyword_mentions={}, cue_mentions={}), "exam")
    out = rq.ReviewQAFlow._conclusion(t, 30)
    assert "언급한 후기는 없어요" in out and "없다는 뜻은 아니에요" in out


def test_answer_links_the_review_panel_only_for_a_section_in_the_open_plan(monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    from app.features.chat.flows import review_qa as R
    from app.features.chat.flows.base import FlowContext

    plan = SimpleNamespace(courses=[SimpleNamespace(courseId="c1")])
    monkeypatch.setattr(R.review_swap, "_load", lambda _u, _i: (plan, None))
    monkeypatch.setattr(R.review_topics, "detail", lambda _c, _p: {})
    monkeypatch.setattr(R.ReviewQAFlow, "_one", lambda _self, c, _d, _t: c.course_id)
    monkeypatch.setattr(R.ReviewQAFlow, "_sources", staticmethod(lambda reviews=True: []))
    c = FlowContext("u", "s", date(2026, 12, 11), True, {}, {"plan": {"id": 7}})
    targets = [SimpleNamespace(course_id="c1"), SimpleNamespace(course_id="c2")]
    text = R.ReviewQAFlow()._answer(c, targets, "general", []).text
    assert "c1\n[강의평 보기](/timetable?plans=7&course=c1)" in text and "course=c2" not in text
