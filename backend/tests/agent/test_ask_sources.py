"""Issues #4/#5: suggested questions answer with sources; synthetic sources never look official."""

import asyncio
import re

import pytest

from app.agent import ask
from app.contracts.chat import DeltaEvent, DoneEvent

SUGGESTED = ["수강신청 일정 알려줘", "국가장학금 신청 방법은?", "졸업요건이 궁금해요"]
PHONE = re.compile(r"\d{2,3}-\d{3,4}-\d{4}")


@pytest.fixture(autouse=True)
def _no_real_notices(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "absent.db"))


def db_deadline(notice_id):
    from app import services

    cards = services.get("briefing").today("demo-user").briefings
    return next(str(c.deadline) for c in cards if c.briefingId == notice_id)


def collect(question):
    async def run():
        return [event async for event in ask("demo-user", "s1", question)]

    events = asyncio.run(run())
    done = events[-1]
    assert isinstance(done, DoneEvent), events
    return " ".join(e.text for e in events if isinstance(e, DeltaEvent)), done


@pytest.mark.parametrize("beta", ["0", "1"])
@pytest.mark.parametrize("question", SUGGESTED)
def test_suggested_questions_answer_with_sources(monkeypatch, beta, question):
    monkeypatch.setenv("CP_BETA", beta)
    text, done = collect(question)
    assert done.status == "answered", text
    assert done.sources


def test_national_scholarship_how_to_explains_the_method_and_deadline():
    text, done = collect("국가장학금 신청 방법은?")
    assert "한국장학재단" in text
    db = db_deadline(5501)  # the same notice in the briefing DB decides the date
    year, month, day = (int(p) for p in db.split("-"))
    assert f"{month}월 {day}일" in text
    assert done.deadline == db
    assert any("장학" in s.title for s in done.sources)


def test_graduation_answer_cites_the_graduation_source_not_registration():
    text, done = collect("졸업요건이 궁금해요")
    assert "졸업" in text
    assert "수강신청" not in text
    assert any("졸업" in s.title for s in done.sources)


def test_this_week_question_lists_upcoming_deadlines_from_todays_pick():
    text, done = collect("이번 주에 뭐 해야 해?")
    assert done.status == "answered", text
    assert "마감" in text
    assert [s.url for s in done.sources] == ["briefing:today"]


@pytest.mark.parametrize("question", [*SUGGESTED, "장학금 신청은?", "기숙사 입사 신청은 언제까지야?", "교환학생 지원"])
def test_synthetic_sources_are_labelled_and_not_links_to_real_looking_pages(question):
    _, done = collect(question)
    for source in done.sources:
        # Only the demo host the web app shows as "시연용 합성 출처" (never a link); no real-looking www page.
        assert source.url.startswith("https://demo.skku.edu/corpus/"), source
        assert source.title.startswith("[데모]"), source


@pytest.mark.parametrize("question", ["학생식당 오늘 메뉴 알려줘", "주차장 위치 알려줘"])
def test_held_department_has_no_unverified_phone_number(question):
    _, done = collect(question)
    assert done.status == "held"
    assert done.department is not None
    assert not PHONE.search(done.department.contact)
    assert not PHONE.search(done.department.name)


def test_only_cited_sources_are_listed():
    text, done = collect("장학금 신청은?")
    assert [s.title for s in done.sources] == ["[데모] 국가장학금 신청 안내"]
    assert "[2]" not in text


def test_streamed_sentences_stay_apart_when_the_web_app_concatenates_deltas():
    """The chat screen appends each delta as it arrives; "안내해요.장학금" must read "안내해요. 장학금"."""
    import asyncio

    from app.agent import ask
    from app.contracts.chat import DeltaEvent

    async def go():
        return [e async for e in ask("demo-user", "spacing", "국가장학금 신청 방법은?")]

    raw = "".join(e.text for e in asyncio.run(go()) if isinstance(e, DeltaEvent))
    assert "안내해요. " in raw
    assert not re.search(r"\]\.\S", raw), raw  # "[1].국가장학금": a citation glued to the next sentence
