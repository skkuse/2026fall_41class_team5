import asyncio
from datetime import date

from app.agent.agents.guide import GuideAgent
from app.agent.core.evidence import query_has_sufficient_match
from app.contracts.briefing import BriefingCard, BriefingToday
from app.contracts.chat import DeltaEvent, DoneEvent


def collect(agent, question):
    async def run():
        return [event async for event in agent.ask("reliability-user", "s1", question)]

    return asyncio.run(run())


def text_of(events):
    return " ".join(event.text for event in events if isinstance(event, DeltaEvent))


class StubRegistry:
    def __init__(self, *, activity_name=None, briefing_title=None):
        self.activity_name = activity_name
        self.briefing_title = briefing_title

    async def acall(self, name, *args):
        if name == "notice_search":
            return []
        if name == "activity_recommendations":
            from app.contracts.activity import ActivityCard, ActivityRecommendations

            return ActivityRecommendations(
                activities=[
                    ActivityCard(
                        activityId=1,
                        name=self.activity_name,
                        category="club",
                        division="culture_creation",
                        campus="both",
                        reason="demo",
                    )
                ],
                needsClubDivisions=False,
                generatedAt="2026-12-03T00:00:00+09:00",
            )
        # real tool `briefing_deadlines` returns the cards list (not BriefingToday)
        return BriefingToday(
            briefDate="2026-12-03",
            isStale=False,
            briefings=[
                BriefingCard(
                    briefingId=1,
                    title=self.briefing_title,
                    summary="신청 지원 안내",
                    sourceUrl="https://demo.test/1",
                    reason="synthetic",
                    isPinned=False,
                    deadline="2026-12-20",
                    dday=17,
                    deadlineCertain=True,
                )
            ],
        ).briefings


def test_sufficiency_gate_rejects_unrelated_activity_and_accepts_matching_activity():
    assert not query_has_sufficient_match("양자컴퓨팅 동아리 모집", ["독서 마라톤"])
    assert query_has_sufficient_match("동아리 추천", ["연극 동아리 무대 위의 우리"])


def test_sufficiency_gate_rejects_unrelated_deadline_and_accepts_matching_notice():
    assert not query_has_sufficient_match("교환학생 지원 마감일 알려줘", ["국가장학금 신청 안내"])
    assert query_has_sufficient_match("교환학생 지원 마감일 알려줘", ["2027-1 교환학생 지원 안내"])


def test_activity_probe_withholds_unrelated_demo_recommendation(monkeypatch):
    monkeypatch.setattr(
        GuideAgent,
        "_tools",
        lambda self, user_id, trace: StubRegistry(activity_name="독서 마라톤"),
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "양자컴퓨팅 동아리 모집")
    assert events[-1].status == "held"
    assert "독서 마라톤" not in text_of(events)


def test_matching_activity_is_answered_and_labelled_synthetic(monkeypatch):
    monkeypatch.setattr(
        GuideAgent,
        "_tools",
        lambda self, user_id, trace: StubRegistry(activity_name="인공지능 동아리"),
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "동아리 추천")
    assert events[-1].status == "answered"
    assert "합성" in text_of(events)


def test_deadline_probe_withholds_unrelated_card(monkeypatch):
    monkeypatch.setattr(
        GuideAgent,
        "_tools",
        lambda self, user_id, trace: StubRegistry(briefing_title="국가장학금 신청 안내"),
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "교환학생 지원 마감일 알려줘")
    assert "국가장학금" not in text_of(events)
    # The only matching note is the exchange demo note: quote it (labelled synthetic) or hold.
    done = events[-1]
    assert done.status in {"answered", "held"}
    if done.status == "answered":
        assert "합성" in text_of(events) and "교환학생" in text_of(events)


def test_matching_deadline_card_is_answered_and_labelled(monkeypatch):
    monkeypatch.setattr(
        GuideAgent,
        "_tools",
        lambda self, user_id, trace: StubRegistry(briefing_title="교환학생 지원 안내"),
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "교환학생 지원 마감일 알려줘")
    assert events[-1].status == "answered"
    assert "교환학생" in text_of(events)


def test_unmatched_course_name_is_held_instead_of_listing_other_courses(monkeypatch):
    monkeypatch.setattr(
        "app.agent.tools.catalog.CatalogTool.search",
        lambda self, question, context: [{"name": "자료구조개론", "code": "SWE2015", "section": "01"}],
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "데이터베이스 개론 교수님 누구야?")
    assert isinstance(events[-1], DoneEvent) and events[-1].status == "held"
    assert "자료구조" not in text_of(events)


def test_matching_course_name_still_answers_with_the_named_course(monkeypatch):
    monkeypatch.setattr(
        "app.agent.tools.catalog.CatalogTool.search",
        lambda self, question, context: [
            {"name": "인공지능개론", "code": "SWE-AI", "section": "01", "professor": "이교수"}
        ],
    )
    events = collect(GuideAgent(today=date(2026, 12, 3)), "인공지능개론 교수님 누구야?")
    assert isinstance(events[-1], DoneEvent) and events[-1].status == "answered"
    assert "인공지능개론" in text_of(events)


def test_unrelated_synthetic_corpus_is_withheld_not_cited():
    """Live probe: '휴학 신청 방법' used to cite the unrelated course-registration demo note."""
    agent = GuideAgent()
    events = collect(agent, "휴학 신청 방법")
    assert "수강신청은 2월 28일" not in text_of(events)
    assert events[-1].status == "held"


def test_question_words_are_not_key_terms():
    from app.agent.core.evidence import normalize_query

    assert "언제인가" not in normalize_query("장학금 신청은 언제인가요?").terms
