"""Activity flow: verified open notices only, topic in the title, honest 'none' and student-only filtering.
Plus the committed booklet extract as the club source (no private file needed)."""

from datetime import date

from app.features.chat.flows import club_data as cd
from app.features.chat.flows.activity import ActivityFlow, topics_in
from app.features.chat.flows.base import FlowContext
from app.features.chat.flows.club import ClubFlow


def ctx():
    return FlowContext("u", "s", date(2026, 12, 11), False, {}, {})


def notice(title, deadline="2026-12-20T23:59:00+09:00", category="opportunity"):
    return {"title": title, "url": f"https://www.skku.edu/n/{abs(hash(title))}", "deadline": deadline,
            "category": category}  # fmt: skip


def flow(*rows):
    return ActivityFlow(notices=lambda now: {"opportunities": list(rows), "school": []})


Q = "지금 지원 가능한 학부생 AI 대외활동 있어?"


def test_topic_match_only_from_title_and_targets_as_written():
    f = flow(notice("[SW중심대학] 학부생 AI 해커톤 참가자 모집(~12/20)"), notice("융합기초프로젝트 참가자 모집"))
    assert f.starts(Q) and topics_in(Q) == ["AI"]
    r = f.handle(ctx(), Q)
    assert "AI 해커톤" in r.text and "대상: 학부생" in r.text and "융합기초" not in r.text
    assert r.deadline == "2026-12-20" and len(r.sources) == 1


def test_no_topic_match_is_said_and_others_are_labelled_not_topic_specific():
    r = flow(notice("융합기초프로젝트 참가자 모집(~12.23 수까지)")).handle(ctx(), Q)
    assert "AI 관련 활동 모집은 없어요" in r.text and "AI 전용은 아니" in r.text


def test_graduate_hiring_company_and_scholarship_are_dropped():
    r = flow(
        notice("AI 대학원생 연구 참여자 모집"), notice("AI 스타트업 입주기업 모집"),
        notice("AI 연구원 모집"), notice("AI 장학생 모집", category="scholarship"),
    ).handle(ctx(), Q)  # fmt: skip
    assert r.sources == [] and "없어요" in r.text


def test_word_ai_is_not_found_inside_other_words():
    r = flow(notice("MAIL 서비스 서포터즈 모집")).handle(ctx(), Q)
    assert "AI 관련 활동 모집은 없어요" in r.text


def test_clubs_are_not_activity_turns():
    assert not ActivityFlow().starts("지금 모집하는 동아리 있어?")


def test_committed_booklet_extract_loads_with_campus_division_pages_and_public_links(monkeypatch):
    monkeypatch.delenv("CP_CLUBS_JSON", raising=False)
    data = cd.load()
    assert data.error is None and len(data.clubs) >= 90 and data.skipped == 0
    club = next(c for c in data.clubs if c.name == "스꾸런")
    assert club.campus == cd.BOTH and club.categories == ("스포츠분과",) and club.pages
    assert all(u.startswith("https://www.instagram.com/") for c in data.clubs for u in c.public_urls)


def test_dev_project_group_question_finds_natural_campus_clubs(monkeypatch):
    monkeypatch.delenv("CP_CLUBS_JSON", raising=False)
    f = ClubFlow(clubs_path=cd.COMMITTED)
    q = "자과캠에서 개발 프로젝트 하는 단체 찾아줘"
    assert f.starts(q)
    r = f.handle(FlowContext("u", "s", date(2026, 12, 11), False, {}, {}), q)
    assert r.status == "answered" and "자연과학캠퍼스" in r.text and "모집 중(" not in r.text
    assert "천체" not in r.text  # no category-only padding when direct hits exist
