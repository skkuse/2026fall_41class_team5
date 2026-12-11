"""Extract explicit notice deadlines without an LLM.

A date in a notice is a *deadline* only when the text says so:

* ``~12.07``, ``(~12/08(화)까지)``, ``12월 9일(수)까지``, ``마감: 12/11``: an explicit closing date (certain);
* ``11.30~12.2``, ``12/1~5``, ``2026.12.01-2026.12.05``: a range; its end is the deadline. Certain only next to an
  application word (모집, 신청, 접수, ...); otherwise it is the end of a period (e.g. a course term), uncertain;
* ``12월 10일(목) 오전 10시부터``, ``12.02. – 채용시까지``: a start date (or an open-ended period), never a deadline;
* a bare date in the title (``12/20 특강``) is an uncertain hint, used only when neither the title nor the body
  states a closing date; bare dates in the body are ignored (posting dates, results, events), and so are dates
  marked as an edit/announcement (``[11/26 수정]``, ``12/20 발표``).

Order: a confirmed title deadline, else a confirmed body deadline (so "계절학기 12/22~1/9" in the title does not hide
"수강신청 마감: 12/10" in the body), else the title's unconfirmed one, else the body's, else a bare title date.

In the body a date counts as the deadline only when its own label carries an application word ("모집기간: 12/1 ~
12/5" beats "활동기간: 12/10 ~ 2/28" and an unlabelled "12/15까지"); a date line without words of its own takes a
short heading line above it as its label ("□ 신청기간" / "- 12/1 ~ 12/5"). Among several closing dates the next one
not yet past is used when the reader's day is known (multi-stage notices: "서류 접수 ~12/24" before "2차 합격자 온라인
신청 ~2/15", "입주신청 ~1/16" before "입주 등록 ~2/4"; a later round once the first has passed), else the latest one,
so a notice is hidden only after its last stated date. Numbers that look like dates are rejected: grades ("평점 3.5~4.3"), decimals ("2.5까지"),
fractions ("1/2 학기제"), amounts ("1.5~2.5시간", "1.5배", "2.5%"), a time range on one day ("12/10 14:00~16:00" is
the event day, not a range of days).

A weekday written next to a date must match the calendar, otherwise the date is uncertain. Uncertain dates are never
shown as a D-day and never hide or block a notice (Today's Pick); they only carry a "check the original" hint.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_WEEKDAYS = "월화수목금토일"
_WEEKDAY = r"(?:\s*\(\s*(?P<wd>[월화수목금토일])(?:요일)?\s*\))?"
_TIME = r"(?P<time>\s*(?:오전|오후)?\s*\d{1,2}\s*(?::\s*\d{2}|시(?:\s*\d{1,2}\s*분)?))?"
_DATE = re.compile(
    r"(?<![\d.])"
    r"(?:"
    r"(?P<y1>20\d{2})\s*(?:년|[./-])\s*(?P<m1>\d{1,2})\s*(?:월|[./-])\s*(?P<d1>\d{1,2})(?!\d)\s*(?:일|\.)?"
    r"|(?P<m2>\d{1,2})\s*월\s*(?P<d2>\d{1,2})(?!\d)\s*일?"
    r"|(?P<m3>\d{1,2})\s*(?P<sep>[./])\s*(?P<d3>\d{1,2})(?!\d)(?P<dot>\.)?"
    r")" + _WEEKDAY + _TIME
)
# "~5", "~ 5일(금)": the end of a short range that repeats only the day ("12/1~5", "12월 1일~5일").
_DAY_ONLY = re.compile(
    r"\s*(?P<d>\d{1,2})(?![\d./월:])\s*일?(?!\s*(?:시|분|명|개|인|회|차|학점|점|%|원|주|개월))" + _WEEKDAY + _TIME
)
# "12/10 14:00~16:00": a time range on one day (the date is the event day, not a range start).
_TIME_NEXT = re.compile(r"\s*(?:오전|오후)?\s*\d{1,2}\s*(?::|시)")
# "평점 3.5~4.3", "학점 3.0 이상": grades written like dotted dates.
_SCORE_BEFORE = re.compile(r"(?:평점|학점|성적|평균|GPA|gpa|점수)[^\n]{0,8}$")
_AFTER = re.compile(r"\s*[)\]]?\s*(?P<word>까지|마감|부터|시작|개시|오픈|~)")
_BEFORE_END = re.compile(r"(?:마감일?|기한)\s*[:：]?\s*$")
_TILDE_BEFORE = re.compile(r"~\s*$")
_APPLY = re.compile(r"모집|신청|접수|공모|지원|제출|마감|기한|납부|등록|선발")
# "(마감) 전남대학교: 10/25까지": a finished item in a rolling list, not an application word.
_CLOSED_MARK = re.compile(r"[(\[]\s*마감\s*[)\]]")
# "(완료)", "[마감]", "(조기마감)" in a title: the office closed the whole notice ("(마감임박)" is still open).
_CLOSED_TITLE = re.compile(r"[(\[<]\s*(?:조기\s*)?(?:마감|완료|종료)\s*[)\]>]")
# "2026.12.02. – 채용시까지", "12/1 - 충원 시까지": an open-ended period; the date is its start.
_OPEN_END = re.compile(r"\s*[)\]]?\s*[-–—~]\s*(?:[가-힣]{1,4}\s*)?(?:채용|충원|선발|모집|마감|소진|완료|종료)\s*시")
# "1/2 학기제", "3/4분기", "1.5~2.5시간", "1.5배", "2.5%": fractions and amounts, never dates.
_UNIT_AFTER = re.compile(r"\s*(?:학기|분기|등분|이상|이하|배|학년|시간(?!표)|%|점(?![가-힣]))")
# "[11/26 수정]", "12/20 발표": an edit or announcement date, not a deadline (when nothing else marks it).
_ANNOUNCED_AFTER = re.compile(r"\s*[)\]]?\s*(?:수정|개정|변경|게시|등록|발표|공고)")
_TILDES = re.compile(r"[～∼〜]")
# A dash between two dates is a range: "12/1-12/5", "2026.12.01-2026.12.05" (not "2026-12-01", not phone numbers).
_DASH_RANGE = re.compile(r"(?<=[\d).])\s*-\s*(?=(?:20\d{2}\s*[./-]\s*)?\d{1,2}\s*[./월])")
_WORD = re.compile(r"[가-힣A-Za-z]")
# "가. 전 계열 공통: 12.14~12.18" under the heading "1. 1차 신청기간": a sub-item naming a group, not a period.
_SUB_ITEM = re.compile(r"\s*(?:[가-하]\.|\d{1,2}\)|[-·•○◦▪]|\(\d{1,2}\))\s*[^:：\n]{1,15}[:：]\s*$")
_SECTION_MARK = re.compile(r"\s*(?:\d{1,2}[.)]|[가-하][.)]|[IVXⅠ-Ⅻ]+\.|[□■○●◆◇▶※-])\s*")
_OTHER_PERIOD = re.compile(r"활동|교육|운영|행사|연수|수업|강의|일시|발표|심사|면접|입주|결과|합격|시험|진행")
_CONTEXT = 25  # body: characters before a date that may hold its application word ("신청기간: ")
_CONTEXT_AFTER = 12  # body: characters after it ("12.11.(금)까지 제출")
_EARLIEST, _LATEST = -60, 305  # days relative to the posting date for a date written without a year


@dataclass(frozen=True)
class _Mention:
    start: int
    end: int
    value: date
    weekday_ok: bool
    role: str  # end | range_end | start | bare


def _posted(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value[:10])


def _as_date(year: int | None, month: int, day: int, posted: date) -> date | None:
    """A written year wins; otherwise the year that puts the date in [posted - 60 days, posted + 305 days].

    So a December post's "1/9" is next January, and a slightly back-dated "11/29" on a 12/1 post stays in the
    same year (expired) instead of jumping a year ahead.
    """
    years = [year] if year is not None else [posted.year - 1, posted.year, posted.year + 1]
    for y in years:
        try:
            value = date(y, month, day)
        except ValueError:
            continue
        if year is not None or _EARLIEST <= (value - posted).days <= _LATEST:
            return value
    return None


def _weekday_ok(value: date, written: str | None) -> bool:
    return not written or _WEEKDAYS[value.weekday()] == written


def _short_range_end(text: str, pos: int, start: date) -> tuple[re.Match, date] | None:
    """ "12/1~5": the day-only end of a range that starts at `start` (rolls into the next month if needed)."""
    m = _DAY_ONLY.match(text, pos)
    if not m:
        return None
    day = int(m["d"])
    try:
        value = start.replace(day=day)
    except ValueError:
        return None
    if value < start:
        nxt = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        try:
            value = nxt.replace(day=day)
        except ValueError:
            return None
    return m, value


def _dotted_is_date(m: re.Match, text: str, before: str, word: str, tilde: bool, labelled: bool, joined: bool) -> bool:
    """A year-less "M.D" is a date only with a date cue: "2.5까지", "4.0 만점", "평점 3.5~4.3" are numbers."""
    if _SCORE_BEFORE.search(text[max(0, m.start() - 16) : m.start()]):  # the pattern spans at most 11 chars
        return False
    if m["wd"] or m["time"] or m["dot"] or labelled or word == "~":
        return True
    # "(~12.07" opens a deadline; "3.0~4.3" is a number range unless the left side was itself a date.
    return tilde and (joined or not re.search(r"\d\s*~\s*$", before))


def _mentions(text: str, posted: date) -> list[_Mention]:
    found: list[_Mention] = []
    for m in _DATE.finditer(text):
        if found and m.start() < found[-1].end:  # already consumed as a short range end
            continue
        year = int(m["y1"]) if m["y1"] else None
        value = _as_date(year, int(m["m1"] or m["m2"] or m["m3"]), int(m["d1"] or m["d2"] or m["d3"]), posted)
        if value is None or _UNIT_AFTER.match(text, m.end()):
            continue
        before = text[max(0, m.start() - 12) : m.start()]
        after = _AFTER.match(text, m.end())
        word = after["word"] if after else ""
        tilde_before = bool(_TILDE_BEFORE.search(before))
        labelled = bool(_BEFORE_END.search(before))
        previous = found[-1] if found else None
        joined = previous is not None and not text[previous.end : m.start()].replace("~", "").strip(" ([")
        if m["sep"] == "." and not _dotted_is_date(m, text, before, word, tilde_before, labelled, joined):
            continue
        if _OPEN_END.match(text, m.end()):
            role = "start"  # "12/2 – 채용시까지": no closing date
        elif word == "~" and m["time"] and _TIME_NEXT.match(text, after.end()):
            role = "bare"  # "12/10 14:00~16:00": one day
        elif word in ("부터", "시작", "개시", "오픈", "~"):
            role = "start"
        elif word in ("까지", "마감") or labelled:
            role = "end"
        elif tilde_before:
            role = "range_end" if joined else "end"
        else:
            role = "bare"
        if role == "bare" and _ANNOUNCED_AFTER.match(text, m.end()):
            continue
        found.append(_Mention(m.start(), m.end(), value, _weekday_ok(value, m["wd"]), role))
        if word == "~" and after:
            short = _short_range_end(text, after.end(), value)
            if short:
                end_match, end_value = short
                end_word = _AFTER.match(text, end_match.end())
                role = "end" if end_word and end_word["word"] in ("까지", "마감") else "range_end"
                ok = _weekday_ok(end_value, end_match["wd"])
                found.append(_Mention(end_match.start(), end_match.end(), end_value, ok, role))
    return found


def _range_start(mentions: list[_Mention], index: int) -> int:
    """Text offset where the range ending at mentions[index] begins (its start date, if any)."""
    if index > 0 and mentions[index - 1].role == "start":
        return mentions[index - 1].start
    return mentions[index].start


def _label_start(text: str, mentions: list[_Mention], index: int) -> int:
    """Where the label of a closing date begins: at its range's start date ("신청 기간: 11.30 ~ 12.11 23:59까지")."""
    m = mentions[index]
    if m.role == "range_end":
        return _range_start(mentions, index)
    previous = mentions[index - 1] if index else None
    if previous and previous.role == "start" and not text[previous.end : m.start].replace("~", "").strip():
        return previous.start
    return m.start


def _heading_above(text: str, line_start: int) -> int | None:
    """Start of a short heading line ("□ 신청기간") right above the line at `line_start` (blank lines skipped)."""
    end = line_start - 1  # the newline that ends the line above
    while end > 0:
        start = text.rfind("\n", 0, end) + 1
        heading = text[start:end].strip()
        if heading:
            return start if len(heading) <= _CONTEXT else None
        end = start - 1
    return None


def _section_heading(line: str) -> bool:
    """ "1. 1차 신청기간", "□ 접수 기간": a title line, not a field ("신청 방법: 온라인") and without a date of its own."""
    rest = line[_SECTION_MARK.match(line).end() :]
    return not re.search(r"[:：]|\d\s*[./월]\s*\d", rest)


def _label(text: str, mentions: list[_Mention], index: int, start: int) -> str:
    """Body text that names the date at mentions[index] (or the range starting at `start`): from the previous date
    or line start (at most _CONTEXT chars) up to it, plus the rest of its line up to the next date. A date line
    without words of its own ("- 12/1 ~ 12/5"), or one naming only a group ("가. 전 계열 공통: 12/14 ~ 12/18"), is named
    by a short section heading right above it ("1. 1차 신청기간"; no field or date of its own for the second kind)."""
    mention = mentions[index]
    # mentions are in text order and never overlap: the nearest earlier one that ends before `start`
    prev_end = next((mentions[j].end for j in range(index - 1, -1, -1) if mentions[j].end <= start), 0)
    line_start = text.rfind("\n", 0, start) + 1
    lo = max(prev_end, line_start, start - _CONTEXT)
    own = text[line_start:start]
    if line_start > 0 and _WORD.search(own) is None:
        heading = _heading_above(text, line_start)
        if heading is not None:
            lo = max(prev_end, heading)
    elif line_start > 0 and _SUB_ITEM.fullmatch(own) and not _APPLY.search(own) and not _OTHER_PERIOD.search(own):
        heading = _heading_above(text, line_start)
        if heading is not None and _section_heading(text[heading : line_start - 1]):
            lo = max(prev_end, heading)
    line_end = text.find("\n", mention.end)
    nxt = mentions[index + 1].start if index + 1 < len(mentions) else len(text)
    hi = min(nxt, len(text) if line_end < 0 else line_end, mention.end + _CONTEXT_AFTER)
    return text[lo:start] + " " + text[mention.end : hi]


def _applies(label: str) -> bool:
    return bool(_APPLY.search(_CLOSED_MARK.sub(" ", label)))


def _next(mentions: list[_Mention], today: date | None) -> _Mention:
    """The first closing date on or after `today`; without `today`, or when all have passed, the last one."""
    upcoming = [m for m in mentions if today and m.value >= today]
    return min(upcoming, key=lambda m: m.value) if upcoming else max(mentions, key=lambda m: m.value)


def _closing(text: str, mentions: list[_Mention], *, is_title: bool, today: date | None) -> tuple[date, bool] | None:
    """The stated closing date: an explicit end, else the end of a range; the next one not yet past (`_next`).

    Title: the whole title is the label; an explicit end beats a range end and is certain on its own, a range end is
    certain only in a title with an application word. Body: only a date whose own label has an application word is
    certain ("신청기간: 12/1~12/5" over "교육 ~12/15"); without one the latest end is a hint.
    """
    ends = [(i, m) for i, m in enumerate(mentions) if m.role in ("end", "range_end")]
    if not ends:
        return None
    if not is_title:
        labelled = [m for i, m in ends if _applies(_label(text, mentions, i, _label_start(text, mentions, i)))]
        if labelled:
            best = _next(labelled, today)
            return best.value, best.weekday_ok
    role = "end" if any(m.role == "end" for _, m in ends) else "range_end"
    best = _next([m for _, m in ends if m.role == role], today)
    certain = is_title and (role == "end" or _applies(text))
    return best.value, best.weekday_ok and certain


def _normalise(text: str) -> str:
    return _DASH_RANGE.sub(" ~ ", _TILDES.sub("~", text or ""))


def marked_closed(title: str) -> bool:
    """The title says the notice is over ("(완료)", "[마감]", "(조기마감)"), whatever dates the text lists."""
    return bool(_CLOSED_TITLE.search(title or ""))


def extract_deadline(
    title: str, text: str, posted_at: date | datetime | str, today: date | None = None
) -> tuple[date | None, bool]:
    """Return the closing date and whether the text states it explicitly (see module docstring).

    `today`: the reader's day, to pick the next of several closing dates (the crawler passes none: the latest).
    """
    posted = _posted(posted_at)
    title, text = _normalise(title), _normalise(text)
    in_title = _mentions(title, posted)
    title_end = _closing(title, in_title, is_title=True, today=today)
    if title_end and title_end[1]:
        return title_end
    body_end = _closing(text, _mentions(text, posted), is_title=False, today=today)
    if body_end and body_end[1]:
        return body_end  # a confirmed body deadline beats a title hint (a course term in the title)
    if title_end or body_end:
        return title_end or body_end
    bare = [m for m in in_title if m.role == "bare"]
    return (bare[0].value, False) if bare else (None, False)
