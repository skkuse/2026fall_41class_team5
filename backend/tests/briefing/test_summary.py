"""Card summaries for crawled notices: the notice's own first informative sentence, checked before users see it.

Texts below are shaped like real SKKU notice bodies (2026-12-06 collection) but written for the tests.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import pytest  # noqa: E402
from _isolation import _no_private_notices  # noqa: E402,F401
from tools.crawl import store  # noqa: E402

from app.features.briefing import summary  # noqa: E402
from app.features.briefing.repo import BriefingRepository  # noqa: E402
from app.features.briefing.service import Service  # noqa: E402

TODAY = datetime.now(timezone(timedelta(hours=9))).date()


@pytest.mark.parametrize(
    ("title", "body", "expected"),
    [
        # The header repeating the title, notes and blank lines are skipped.
        (
            "2026 IT 미래인재 성장지원 프로그램 3기 참가자 모집 안내",
            "[2026 IT 미래인재 성장지원 프로그램 3기 참가자 모집]\n\n※ 본 내용은 메일로도 안내됩니다.\n"
            "자립준비청년의 IT 역량을 키우는 교육 프로그램 참가자를 모집합니다.\n■ 지원내용\n① 교육지원금 330만원",
            "자립준비청년의 IT 역량을 키우는 교육 프로그램 참가자를 모집합니다.",
        ),
        # A greeting is not information.
        (
            "외국인 유학생 인권 실태조사",
            "(※ This information will be sent by email.)\n안녕하세요, 인권센터입니다. "
            "외국인 유학생이 학업과 생활에서 겪는 어려움을 알아보는 설문에 참여해 주세요.",
            "외국인 유학생이 학업과 생활에서 겪는 어려움을 알아보는 설문에 참여해 주세요.",
        ),
        # Bullets and numbering are dropped from the chosen sentence.
        (
            "연구실 행정 직원 채용 안내",
            "다 음\n1. 신소재공학부 연구실에서 근무할 랩 매니저를 다음과 같이 모집하오니 많은 지원 바랍니다.",
            "신소재공학부 연구실에서 근무할 랩 매니저를 다음과 같이 모집하오니 많은 지원 바랍니다.",
        ),
        # Only fields, no sentence: the first fields joined.
        (
            "백일장 대회 안내",
            "행사명 : 대학생 백일장\n주최 : 신문사\n참가대상 : 국내 대학 재학생 및 휴학생\n대회방식 : 글쓰기 180분",
            "행사명 : 대학생 백일장 · 주최 : 신문사 · 참가대상 : 국내 대학 재학생 및 휴학생",
        ),
        # Contact lines and links never reach a card.
        (
            "운동장 사용 신청 안내",
            "※ 오픈채팅방: https://open.kakao.com/o/abc\n문의: 02-760-0000 / sports@example.ac.kr\n"
            "겨울방학 동안 운동장을 쓰려는 단체는 사용 신청서를 제출해 주세요.",
            "겨울방학 동안 운동장을 쓰려는 단체는 사용 신청서를 제출해 주세요.",
        ),
        # One-line bodies (pages without line breaks): contacts drop only their own sentence.
        (
            "연구센터 전담연구원 채용 공고",
            "[연구센터 전담연구원 채용 공고] 연구역량을 갖춘 인재를 다음과 같이 채용하오니 많은 응모 바랍니다. "
            "제출방법: 이메일 접수 (lab@example.ac.kr) 제출기한: 채용시까지",
            "연구역량을 갖춘 인재를 다음과 같이 채용하오니 많은 응모 바랍니다.",
        ),
        (
            "유학생 인권 실태조사",
            "(※ 본 내용은 메일로 안내될 예정입니다.) 안녕하세요, 인권센터입니다. "
            "유학생이 겪는 어려움을 알아보는 설문에 참여해 주세요. 문의: 02-760-0000",
            "유학생이 겪는 어려움을 알아보는 설문에 참여해 주세요.",
        ),
        (
            "제42회 수선포럼 개최 안내",
            "<제42회 수선포럼 개최> 일시: 2026년 12월 16일(수) 16:00~17:30 장소: 연구원 컨퍼런스룸",
            "일시: 2026년 12월 16일(수) 16:00~17:30 장소: 연구원 컨퍼런스룸",
        ),
        # Meeting ids and passwords are access details, not a summary; "ㅇ" is a bullet.
        (
            "진학설명회 개최 안내",
            "ㅇ 일시: 12/2(수) 17:00\nㅇ 장소: 온라인 ZOOM 876 9419 1690 (PW1202)\nㅇ 대상: 학부대학원연계과정 희망 학생",
            "일시: 12/2(수) 17:00 · 대상: 학부대학원연계과정 희망 학생",
        ),
        # A header that nearly repeats the title is skipped too.
        (
            "2027학년도 1학기 대계열 학과진입 안내",
            "2027학년도 1학기 학과진입 안내\n신청대상: 대계열로 입학하여 1학년 2학기 이상 재학 중인 학생",
            "신청대상: 대계열로 입학하여 1학년 2학기 이상 재학 중인 학생",
        ),
        ("본문 없는 공지", "", ""),
        ("본문 없는 공지", None, ""),
    ],
)
def test_extract(title, body, expected):
    assert summary.extract(title, body) == expected


def test_a_long_sentence_is_cut_at_a_word_with_an_ellipsis():
    body = "본교 재학생의 인성 함양 및 인성교육 프로그램의 지속 확산을 위하여 " * 4 + "캠프를 시행합니다."
    text = summary.extract("리더캠프 참여자 모집", body)
    assert len(text) <= summary.MAX_CHARS and text.endswith("…")
    assert body.startswith(text[:-1].rstrip())


def test_dotted_dates_do_not_end_a_sentence():
    body = "일시: 2026. 12. 16.(수) 16:00 사회과학연구원에서 포럼을 엽니다. 누구나 참석할 수 있습니다."
    assert summary.extract("포럼 안내", body) == "일시: 2026. 12. 16.(수) 16:00 사회과학연구원에서 포럼을 엽니다."


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "empty"),
        ("가" * (summary.MAX_CHARS + 1), "too_long"),
        ("문의는 sports@example.ac.kr 로 해 주세요.", "contact"),
        ("자세한 내용은 https://example.com 참고", "contact"),
        ("담당자 010-1234-5678", "contact"),
        ("신청은 12월 24일까지입니다.", "unsupported_fact"),  # the notice never says 12/24
        ("교육지원금은 500만원입니다.", "unsupported_fact"),
    ],
)
def test_check_rejects(text, problem):
    body = "참가자를 모집합니다. 신청은 12월 20일까지, 교육지원금 330만원."
    assert problem in summary.check(text, "참가자 모집", body)


def test_check_accepts_facts_the_notice_states():
    body = "참가자를 모집합니다. 신청은 12월 20일까지, 교육지원금 330만원."
    assert summary.check("신청은 12/20까지, 교육지원금 330만원입니다.", "참가자 모집", body) == []


def test_today_shows_the_extract_on_real_cards(tmp_path, monkeypatch):
    db = store.open_db(tmp_path / "notices.db")
    store.upsert(
        db,
        {
            "source_id": "src_t",
            "url": "https://real.test/1",
            "title": "교내 장학생 모집 안내",
            "posted_at": TODAY.isoformat(),
            "body": "[교내 장학생 모집 안내]\n※ 문의: 02-760-0000\n성적 우수 재학생을 위한 교내 장학생을 모집합니다.",
            "deadline": None,
            "deadline_certain": 0,
        },
        "n",
    )
    db.close()
    monkeypatch.setenv("CP_NOTICES_DB", str(tmp_path / "notices.db"))
    cards = Service(BriefingRepository(tmp_path / "briefing.db")).today("demo-user").briefings
    card = next(c for c in cards if c.title == "교내 장학생 모집 안내")
    assert card.summary == "성적 우수 재학생을 위한 교내 장학생을 모집합니다."
