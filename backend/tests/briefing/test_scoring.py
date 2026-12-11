from datetime import date, timedelta

from _isolation import _no_private_notices  # noqa: E402,F401

from app.features.briefing.scoring import rank_candidates, score_candidate


def test_score_uses_weights_and_reason_has_at_most_two_contributors():
    candidate = {
        "briefing_id": 1,
        "title": "장학금 신청",
        "deadline": date.today() + timedelta(days=2),
        "target_score": 1.0,
        "interest_score": 0.8,
        "trend_score": 0.5,
        "viewed": False,
        "pinned": False,
    }
    result = score_candidate(candidate, today=date.today())
    assert result.score > 0
    assert result.reason.count(" · ") <= 1
    assert "마감 D-2" in result.reason


def test_rank_candidates_pins_first_and_filters_expired():
    today = date.today()
    candidates = [
        {"briefing_id": 1, "title": "expired", "deadline": today - timedelta(days=1), "pinned": True},
        {"briefing_id": 2, "title": "later", "deadline": today + timedelta(days=10), "pinned": False},
        {"briefing_id": 3, "title": "soon", "deadline": today + timedelta(days=1), "pinned": True},
    ]
    ranked = rank_candidates(candidates, today=today)
    assert [item.briefing_id for item in ranked] == [3, 2]
