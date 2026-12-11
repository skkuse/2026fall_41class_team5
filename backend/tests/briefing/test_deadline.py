from datetime import date

import pytest
from _isolation import _no_private_notices  # noqa: E402,F401

from app.features.collect.deadline import extract_deadline, marked_closed

NOV25 = date(2026, 11, 25)


@pytest.mark.parametrize(
    ("title", "text", "posted", "expected", "certain"),
    [
        # Original plan formats (p.12) keep working.
        ("신청 안내 (~12/3)", "", date(2026, 11, 20), date(2026, 12, 3), True),
        ("모집 (11/30~12/9)", "", date(2026, 11, 1), date(2026, 12, 9), True),
        ("모집 (~12/08(화)까지)", "", date(2026, 11, 1), date(2026, 12, 8), True),
        ("신청 마감", "신청 기간은 1/9까지입니다.", date(2026, 11, 20), date(2027, 1, 9), True),
        ("공지", "마감일은 별도 안내", date(2026, 11, 20), None, False),
        # Issue #1: real SKKU scholarship titles with dotted dates, weekday and time.
        ("세아해암학술장학재단 장학생 선발 (~12.07(월) 09:00까지)", "", NOV25, date(2026, 12, 7), True),
        ("운해장학재단 장학생 선발 안내(~12.14(월) 09:00까지)", "", NOV25, date(2026, 12, 14), True),
        ("교내 장학 신청 (~12. 14.(월))", "", NOV25, date(2026, 12, 14), True),
        ("연구 참여자 모집 (~12.7.(월) 오전 9시)", "", NOV25, date(2026, 12, 7), True),
        ("현장실습 모집 (11.30~12.2)", "", NOV25, date(2026, 12, 2), True),
        ("해외연수 신청 (~2027.1.9)", "", NOV25, date(2027, 1, 9), True),
        ("교환학생 모집 (~2027. 1. 8.(금))", "", NOV25, date(2027, 1, 8), True),
        ("서포터즈 모집 2027년 1월 9일(토)까지", "", NOV25, date(2027, 1, 9), True),
        ("행사 참가 신청 12월 9일(수)까지", "", date(2026, 12, 1), date(2026, 12, 9), True),
        ("근로장학생 모집 ~ 12월 14일", "", NOV25, date(2026, 12, 14), True),
        ("공모전 접수마감 12/11", "", NOV25, date(2026, 12, 11), True),
        ("공모전 안내 (마감: 12.11(금))", "", NOV25, date(2026, 12, 11), True),
        # December post naming January rolls over to next year; a back-dated date stays in its year.
        ("겨울 인턴 모집 (~1/9)", "", date(2026, 12, 20), date(2027, 1, 9), True),
        ("모집 연장 (~11/29)", "", date(2026, 12, 1), date(2026, 11, 29), True),
        ("모집 (~12/28)", "", date(2027, 1, 5), date(2026, 12, 28), True),
        # Several rounds: the latest closing date, so the notice is not hidden while round 2 is open.
        ("튜터 모집 (1차 ~12/3, 2차 ~12/10)", "", NOV25, date(2026, 12, 10), True),
        # Weekday that does not match the calendar: keep the date but do not trust it.
        ("행사 참가 신청 12월 10일(수)까지", "", date(2026, 12, 1), date(2026, 12, 10), False),
        # A range without an application word is a period (e.g. a course term), not a confirmed deadline.
        ("겨울 계절학기 운영 (12/21~1/8)", "", date(2026, 12, 1), date(2027, 1, 8), False),
        # A bare title date is only a hint.
        ("12/20 진로 특강 안내", "", NOV25, date(2026, 12, 20), False),
        # Other range separators and short ranges.
        ("현장실습 모집 (11/30∼12/2)", "", NOV25, date(2026, 12, 2), True),
        ("현장실습 모집 (11.30～12.2)", "", NOV25, date(2026, 12, 2), True),
        ("봉사단 모집 (12/1~5)", "", NOV25, date(2026, 12, 5), True),
        ("봉사단 모집 (12월 1일~5일(토))", "", NOV25, date(2026, 12, 5), True),
        ("튜터 모집 (11/28~3)", "", date(2026, 11, 20), date(2026, 12, 3), True),
        ("안내", "접수 기간: 2026.12.01-2026.12.05", NOV25, date(2026, 12, 5), True),
        ("안내", "신청기간: 12/1～12/5", NOV25, date(2026, 12, 5), True),
        ("공모전 모집 (12/1 - 12/9)", "", NOV25, date(2026, 12, 9), True),
    ],
)
def test_extract_deadline_formats(title, text, posted, expected, certain):
    assert extract_deadline(title, text, posted) == (expected, certain)


@pytest.mark.parametrize(
    ("title", "text"),
    [
        # Issue #1: a start date is not a deadline.
        ("[12월 10일(목) 오전 10시부터 신청 가능] 겨울 계절학기 수강신청", ""),
        ("신청 12/10부터 선착순", ""),
        # Fractions and decimals are not dates.
        ("1/2 학기제 운영 안내", ""),
        ("3/4분기 실적 보고", ""),
        ("평점 3.5 이상 장학생 모집", ""),
        ("성적 장학 기준 4.0 만점 안내", ""),
        # Bare dates in the body are noise (posting dates, results, events).
        ("공지", "자세한 일정은 12/3을 참고하세요."),
        ("장학 안내", "게시일 2026.11.24 담당 부서 학생지원팀"),
        # Phone numbers and impossible dates.
        ("문의 안내", "문의: 02-760-1234"),
        ("안내 (~13/40)", ""),
        ("1-2학기 연계 과정 안내", ""),
        ("과정 안내", "운영: ~ 1/2 학기제 적용"),
        # Decimals with 까지/마감 are amounts, not dates.
        ("장학 안내", "최대 2.5까지 지원"),
        ("장학 안내", "평점 3.5 마감 기준 적용"),
        # Edit and announcement dates in the title.
        ("[11/26 수정] 장학 안내", ""),
        ("합격자 12/20 발표", ""),
    ],
)
def test_extract_deadline_rejects_non_deadlines(title, text):
    assert extract_deadline(title, text, NOV25) == (None, False)


def test_title_wins_over_body_dates():
    body = "결과 발표: 12.15(화) / 문의는 12/1까지 메일로"
    assert extract_deadline("장학생 선발 (~12.07(월) 09:00까지)", body, NOV25) == (date(2026, 12, 7), True)


def test_body_application_period_after_a_start_date_title():
    title = "[12월 10일(목) 오전 10시부터 신청 가능] 겨울 계절학기 수강신청"
    body = "신청기간: 2026. 12. 10.(목) ~ 12. 18.(금) 17:00\n결과 발표: 12. 22.(화)"
    assert extract_deadline(title, body, date(2026, 12, 1)) == (date(2026, 12, 18), True)


def test_body_range_needs_nearby_application_word():
    body = "프로그램 기간은 12/21~1/8 입니다. 자세한 사항은 홈페이지를 참고하세요."
    assert extract_deadline("겨울 프로그램 안내", body, date(2026, 12, 1)) == (date(2027, 1, 8), False)


@pytest.mark.parametrize("value", ["(~12/3)", "(11/30~12/9)", "(~12/08(화)까지)", "12월 8일까지", "(~12.07(월))"])
def test_extract_deadline_accepts_text_in_either_field(value):
    assert extract_deadline(value, "", date(2026, 12, 1))[0] is not None
    assert extract_deadline("안내", f"신청 {value}", date(2026, 12, 1))[0] is not None


def test_posted_at_accepts_iso_strings_and_datetimes():
    from datetime import datetime

    assert extract_deadline("모집 (~12/3)", "", "2026-11-20T09:00:00+09:00") == (date(2026, 12, 3), True)
    assert extract_deadline("모집 (~12/3)", "", datetime(2026, 11, 20, 9)) == (date(2026, 12, 3), True)


def test_body_closing_date_beats_a_bare_title_date():
    assert extract_deadline("12/20 진로 특강 안내", "신청 마감: 12/15까지", NOV25) == (date(2026, 12, 15), True)
    title = "[11/26 수정] 국가장학금 2차 신청 안내"
    assert extract_deadline(title, "신청기간: 11/24~12/10", NOV25) == (date(2026, 12, 10), True)


def test_dotted_dates_need_a_date_cue():
    assert extract_deadline("안내", "접수 마감 12.11", NOV25) == (date(2026, 12, 11), True)
    assert extract_deadline("안내", "신청 ~12.11", NOV25) == (date(2026, 12, 11), True)
    assert extract_deadline("안내", "12.11.(금)까지 제출", NOV25) == (date(2026, 12, 11), True)


@pytest.mark.parametrize(
    ("title", "text", "expected", "certain"),
    [
        # A time range after a date is one day's event, not a range of days.
        ("취업특강 신청 안내 (12/10 14:00~16:00)", "", date(2026, 12, 10), False),
        ("특강 안내 (12/20 14:00~16:00)", "", date(2026, 12, 20), False),
        ("안내", "신청: 12/10(목) 14:00~17:00", None, False),
        ("멘토링 (12/1~5명)", "", None, False),
        # Grade ranges are numbers.
        ("평점 3.0-4.5 학생 장학금 신청", "", None, False),
        ("장학 신청", "직전학기 평점 3.0~4.3 학생 대상", None, False),
        ("장학 신청", "평점 3.5~4.3 학생 대상", None, False),
        # In the body, the end next to an application word wins over a later activity/payment period.
        ("교환학생 모집", "신청 ~12/7(월), 파견 기간 ~2027.6.30", date(2026, 12, 7), True),
        ("장학 안내", "서류 제출: ~12/7까지 / 장학금 지급: 2027. 2. 28.까지", date(2026, 12, 7), True),
        ("안내", "1. 모집기간: 12/1 ~ 12/5\n2. 활동기간: 12/10 ~ 2/28", date(2026, 12, 5), True),
        ("안내", "수강신청: 12/10~12/12\n 수업기간: 12/21~1/8", date(2026, 12, 12), True),
        # Several application rounds in the body: the latest round.
        ("튜터 모집", "1차 신청: ~12/3\n2차 신청: ~12/10", date(2026, 12, 10), True),
        # A body end with no application word anywhere near it is only a hint.
        ("안내", "파견 기간 ~2027.6.30", date(2027, 6, 30), False),
    ],
)
def test_review_findings(title, text, expected, certain):
    assert extract_deadline(title, text, NOV25) == (expected, certain)


@pytest.mark.parametrize(
    ("title", "text", "posted", "expected", "certain"),
    [
        # Hours, multiples and percentages are numbers: "1.5~2.5시간" is not Jan 5 - Feb 5 (it hid the notice).
        ("주 1.5~2.5시간 근로장학생 모집", "", date(2026, 3, 10), None, False),
        ("근로장학생 모집", "주당 1.5~2.5 시간 근무, 시급 1.5배", date(2026, 3, 10), None, False),
        ("지원금 2.5~3.5% 인상 신청 안내", "", date(2026, 3, 10), None, False),
        ("시설 점검 신청 (12/5 점검)", "", NOV25, date(2026, 12, 5), False),  # "점" of 점검 is not a unit
        # A labelled application range beats an unlabelled closing date in the body.
        ("교육 안내", "교육 일정: 12/15(화)까지 온라인 수강\n신청기간: 12/1 ~ 12/5", NOV25, date(2026, 12, 5), True),
        # A certain body deadline beats an uncertain title range (a course term in the title).
        ("겨울 계절학기 12/22~1/9 안내", "수강신청 마감: 12/10", date(2026, 12, 1), date(2026, 12, 10), True),
        ("겨울 계절학기 12/22~1/9 안내", "자세한 내용은 첨부 참고", date(2026, 12, 1), date(2027, 1, 9), False),
        # A short heading line above a date line is its label (SKKU bodies keep <pre> line breaks).
        ("교환학생 안내", "□ 신청기간\n - 12/1(화) ~ 12/5(토)", NOV25, date(2026, 12, 5), True),
        ("교환학생 안내", "□ 신청기간\n\n - 12/1(화) ~ 12/5(토)", NOV25, date(2026, 12, 5), True),
        ("교환학생 안내", "□ 신청기간\n - 12/1 ~ 12/5", NOV25, date(2026, 12, 5), True),
        ("교환학생 안내", "□ 신청기간\n  ~ 12/5", NOV25, date(2026, 12, 5), True),
        ("교환학생 안내", "□ 파견기간\n - 2027.3.1 ~ 2027.6.30", NOV25, date(2027, 6, 30), False),
        # A long sentence above is prose, not a heading.
        (
            "교환학생 안내",
            "올해 선발된 학생은 오리엔테이션 이후 신청서를 다시 작성할 필요가 없습니다\n - 12/1(화) ~ 12/5(토)",
            NOV25,
            date(2026, 12, 5),
            False,
        ),
    ],
)
def test_second_review_findings(title, text, posted, expected, certain):
    assert extract_deadline(title, text, posted) == (expected, certain)


@pytest.mark.parametrize(
    ("title", "text", "expected", "certain"),
    [
        # Open-ended period "from 12/2 until someone is hired": no closing date (it hid a live job post).
        ("연구원 채용 공고 (2026.12.02. – 채용시까지)", "○ 제출기한: 2026.12.02. – 채용시까지", None, False),
        ("행정조교 채용", "접수기간: 12/1 - 충원 시까지", None, False),
        ("행정조교 채용", "접수기간: 12/1 ~ 예산 소진 시까지", None, False),
        # "(마감)" marks a finished item, not an application word: a rolling list stays open on its latest date.
        (
            "계절학기 학점교류 수강 안내 (상시 업데이트)",
            "나. 추천 마감일\n- (마감) 전남대학교: 2026.10.25.(일)까지\n- [마감] 서울시립대학교: 2026.11.10.(화)까지\n"
            "- 서울과학기술대학교: 2026.12.09.(수)까지",
            date(2026, 12, 9),
            False,
        ),
        # The status mark does not remove a real application word from the same label.
        ("장학생 선발", "(마감) 1차 신청: ~11/20\n2차 신청: ~12/10", date(2026, 12, 10), True),
    ],
)
def test_real_collection_findings(title, text, expected, certain):
    """Found by running the extractor over the first real collection (72 notices, 2026-12-06)."""
    assert extract_deadline(title, text, date(2026, 12, 4)) == (expected, certain)


@pytest.mark.parametrize(
    ("title", "closed"),
    [
        ("겨울 계절수업 학점교류 수강 안내(완료)", True),
        ("[재공지] (마감) 동문회 장학생 선발 안내(~12/3)", True),
        ("[마감] 근로학생 모집", True),
        ("멘토링 참가자 모집 (조기마감)", True),
        ("멘토링 참가자 모집 (마감임박)", False),  # closing soon: still open
        ("마감 연장 안내: 장학생 선발", False),
        ("추천 마감일 안내", False),
    ],
)
def test_marked_closed(title, closed):
    assert marked_closed(title) is closed


_STAGES = (
    "입주신청서 및 구비서류 온라인 등록 (홈페이지): 27.1.4(월)~ 1.16(토)\n심사: 27.1.19(화)~1.28(목)\n"
    "합격자 발표: 27.1.29(금) 15시\n입주 등록: 27.1.29(금)~2.4(목)\n입주: 27.2.25(목)~2.27(토)"
)


_ENTRY = (
    "Ⅱ. 계열 신청 안내\r\n\r\n 1. 1차 신청기간\r\n  가. 전 계열 공통: 2026. 12. 14.(월) 10:00∼12. 18.(금) 18:00까지\r\n"
    " 2. 2차 신청기간\r\n  가. 전 계열 공통: 2027. 1. 26.(화)~1. 27.(수)\r\n 3. 유의사항\r\n"
    "  가. 유급 신청은 유급신청 마감일(1. 22.(금))까지 완료"
)


@pytest.mark.parametrize(
    ("title", "text", "today", "expected"),
    [
        # Multi-stage notices: the reader's next closing date, not a later stage for those who passed.
        ("농협장학관 생활생 모집 공고", _STAGES, date(2026, 12, 6), date(2027, 1, 16)),
        ("농협장학관 생활생 모집 공고", _STAGES, date(2027, 1, 20), date(2027, 2, 4)),  # first stage over
        ("농협장학관 생활생 모집 공고", _STAGES, date(2027, 2, 10), date(2027, 2, 4)),  # all over: hidden as before
        ("농협장학관 생활생 모집 공고", _STAGES, None, date(2027, 2, 4)),  # no reader day (crawler): the latest
        (
            "중국정부초청 장학생 선발 안내",
            "가. 1차 서류 접수: 2026. 11. 25.(수) ~ 12. 24.(목) 15:00 도착분까지\n"
            "라. 1차 서류 합격자 발표: 2027. 1. 19.(화) 예정\n"
            "사. 중국 CSC 사이트 온라인 신청: 2027. 2. 1.(월) ~ 2. 15.(월) (2차 합격자에 한함)",
            date(2026, 12, 6),
            date(2026, 12, 24),
        ),
        (
            "학부-대학원 연계 학생 모집",
            "1) 신청 기간: 2026.11.30.(월) ~ 2026.12.11.(금) 23:59까지\n제출기한: 2026.12.15.(화) 16:30 까지",
            date(2026, 12, 6),
            date(2026, 12, 11),
        ),
        # Group sub-items under a numbered section heading take its label ("1. 1" there is not a date).
        ("대계열 학과진입 안내", _ENTRY, date(2026, 12, 6), date(2026, 12, 18)),
        ("대계열 학과진입 안내", _ENTRY, date(2027, 1, 23), date(2027, 1, 27)),
        # Rounds: the open round, then the next one.
        ("장학생 선발", "1차 신청: ~12/5\n2차 신청: ~12/20", date(2026, 12, 4), date(2026, 12, 5)),
        ("장학생 선발", "1차 신청: ~12/5\n2차 신청: ~12/20", date(2026, 12, 6), date(2026, 12, 20)),
        ("멘토링 1차 ~12/5, 2차 ~12/20 모집", "", date(2026, 12, 6), date(2026, 12, 20)),
    ],
)
def test_the_next_closing_date_for_the_reader(title, text, today, expected):
    """Found by comparing LLM summaries with card deadlines on the 2026-12-06 collection (docs/worklogs/p2)."""
    assert extract_deadline(title, text, date(2026, 12, 1), today) == (expected, True)


@pytest.mark.parametrize(
    "text",
    [
        "신청 방법: 온라인 접수\n가. 교육 대상: 12/10 ~ 2/28",  # a field above is not a section heading
        "1. 신청 안내\n가. 활동 기간: 12/10 ~ 2/28",  # the sub-item names another period
        "1. 12/1 신청 안내\n가. 대상 학과: 12/10 ~ 2/28",  # a heading with its own date names that date
    ],
)
def test_a_heading_does_not_label_other_periods(text):
    assert extract_deadline("교육생 안내", text, date(2026, 12, 1), date(2026, 12, 6)) == (date(2027, 2, 28), False)
