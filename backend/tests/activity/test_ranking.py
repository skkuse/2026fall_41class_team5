from datetime import date

import pytest

from app.features.activity import ranking as R

TODAY = date(2026, 12, 1)


def act(**kw):
    base = dict(
        id=1, name="x", category="club", division="sports", campus="both", tags=["t"],
        recruit_start=None, recruit_end=None, trend=0.0, needs_check=False,
    )  # fmt: skip
    return R.Candidate(**(base | kw))


def user(**kw):
    # the division picker seeds division:<x> = 0.6 (plan); the division component reads that weight
    base = {"divisions": {"sports"}, "campus": "natural", "weights": {"division:sports": 0.6}, "feedback": {}}
    return R.UserContext(**(base | kw))


def test_club_formula():
    a = act(trend=1.0, recruit_end="2026-12-01")  # imminence 1.0, campus both 1.0, division 1.0, interest neutral .5
    assert R.score(a, user(), TODAY) == pytest.approx(0.40 * 1 + 0.30 * 0.5 + 0.10 * 1 + 0.10 * 1 + 0.10 * 1)


def test_non_club_formula():
    a = act(category="external", division=None, trend=0.5, recruit_end="2026-12-01")
    assert R.score(a, user(), TODAY) == pytest.approx(0.50 * 0.5 + 0.30 * 1 + 0.20 * 0.5)


def test_exclusions():
    assert R.excluded(act(recruit_end="2026-11-30"), user(), TODAY)  # ended
    assert R.excluded(act(), user(feedback={1: {"not_interested"}}), TODAY)
    assert R.excluded(act(), user(feedback={1: {"participate"}}), TODAY)
    assert not R.excluded(act(), user(feedback={1: {"save"}}), TODAY)
    assert R.excluded(act(), user(weights={"tag:t": -0.4}), TODAY)  # blocked topic
    assert not R.excluded(act(recruit_end=None), user(), TODAY)  # 상시 모집 stays


def test_reason_templates():
    assert "D-3" in R.reason(act(recruit_end="2026-12-04"), user(divisions=set(), weights={}), TODAY)
    assert "상시" in R.reason(act(recruit_end=None), user(divisions=set(), weights={}), TODAY)
    assert R.reason(act(), user(), TODAY)  # never empty


def test_positive_preference_raises_score():
    a = act()
    # plan: division component is binary (weight > 0); a liked tag (max tag weight) is what raises the interest term
    assert R.score(a, user(weights={"division:sports": 0.6, "tag:t": 0.8}), TODAY) > R.score(a, user(), TODAY)
    assert R.score(a, user(weights={}), TODAY) < R.score(a, user(), TODAY)  # no division weight -> component 0


def test_missing_signals_are_renormalized_but_zero_is_available():
    a = act(trend=None, recruitment_status="unknown")
    e = R.explain(a, user(), TODAY)
    assert e.parts == {"division": 1.0, "interest": 0.5, "campus": 1.0}
    assert e.weighted == pytest.approx({"division": 0.5, "interest": 0.1875, "campus": 0.125})
    assert e.score == pytest.approx(0.8125)
    zero = R.explain(act(trend=0.0, recruitment_status="unknown"), user(), TODAY)
    assert zero.parts["trend"] == zero.weighted["trend"] == 0.0
    assert zero.score == pytest.approx(0.65 / 0.9)


def test_club_affiliation_ties_and_reasons():
    a = act(trend=None, recruitment_status="unknown", affiliations=(("sports", "humanities"), ("hobby", "natural")))
    assert R.best_affiliation(a, user(), TODAY).division == "sports"
    campus_only = user(divisions=set(), weights={})
    assert R.best_affiliation(a, campus_only, TODAY).division == "hobby"
    assert R.explain(a, campus_only, TODAY).reason_key == "campus"
    no_signal = user(divisions=set(), campus=None, weights={})
    assert R.explain(a, no_signal, TODAY).reason_key == "unknown"
    assert R.best_affiliation(a, no_signal, TODAY).division == "sports"
    lower_id = act(id=0, trend=None, recruitment_status="unknown")
    assert [x.id for x in R.rank([a, lower_id], no_signal, TODAY)] == [0, 1]


@pytest.mark.parametrize(
    ("weight", "expected"),
    [
        (0.4, "관심 분과(스포츠분과) 일치 · 내 캠퍼스 소속"),
        (0.8, "관심 분과(스포츠분과) 일치 · 소프트웨어 선호 반영"),
    ],
)
def test_real_club_combines_the_largest_two_personal_contributions(weight, expected):
    a = act(trend=None, recruitment_status="unknown", tags=["software"])
    u = user(weights={"division:sports": 0.6, "tag:software": weight})
    result = R.explain(a, u, TODAY)
    assert result.reason_key == "division"
    assert result.score == pytest.approx(0.5 + 0.375 * (1 + weight) / 2 + 0.125)
    assert result.reason == expected


def test_real_club_omits_unknown_tag_without_changing_the_dominant_key():
    a = act(trend=None, recruitment_status="unknown", tags=["unknown_code", "music"])
    u = user(divisions=set(), weights={"tag:unknown_code": 1.0, "tag:music": 0.8})
    result = R.explain(a, u, TODAY)
    assert result.reason_key == "interest"
    assert result.score == pytest.approx(0.5)
    assert result.reason == "내 캠퍼스 소속"
    result = R.explain(a, user(divisions=set(), campus=None, weights=u.weights), TODAY)
    assert result.reason_key == "interest"
    assert result.reason == "동아리 정보를 확인해 보세요"


def test_real_club_reason_does_not_claim_recruitment_popularity_or_behavior():
    a = act(trend=1.0, recruit_end="2026-12-02", recruitment_status="unknown", tags=["music"], campus="humanities")
    u = user(divisions=set(), weights={"tag:music": 0.8})
    assert R.explain(a, u, TODAY).reason == "음악 선호 반영"
    assert (
        R.explain(a, user(divisions=set(), weights={"tag:music": 0.0}), TODAY).reason == "동아리 정보를 확인해 보세요"
    )
