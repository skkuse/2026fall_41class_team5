"""Flow X: another department's courses in Ask Campus (beta, rules only; logic in features/timetable/cross_major).

One conversation, three kinds of turn (the conditions and the candidates stay in `ctx.state`):
1. "2학년이고 전공 위주로, 18학점 들으려고. 다른 경영학과 수업도 들을 수 있을까?" -> a plan: the student's own major
   for the rest of the credits + one 경영학과 section that fits (code-verified), stored so the planner can open it.
2. "경영학과 수업을 듣고 싶어" -> 경영학과 sections of the active catalog. The named department wins over the profile;
   year and credits said earlier are kept for a later plan.
3. "강의평 좀 확인할 수 있을까?" / "그 수업들 강의평 보여줘" -> the review evidence of the candidates just shown.
   No candidates yet -> say so and ask for a course name or code.
Plus "팀플 적은 경영학과 수업으로 바꿔줘": the 타과 section of the plan is replaced by one with fewer team-project
mentions in comparable same-professor reviews; before/after evidence, time check and credits are shown.
Zero sections of the named department -> the checked scope is shown; never other departments or synthetic data.
"""

from __future__ import annotations

import re
from collections import Counter

from app.contracts import timetable as T
from app.contracts.common import Slot
from app.errors import ApiError
from app.features.timetable import catalog_source, commute
from app.features.timetable import cross_major as X

from .base import FlowContext, FlowReply

SEMESTER = "2026-2"  # the only term with a real catalog; never a predicted term here
_COURSE = re.compile(r"수업|과목|강의|전공|듣|수강|개설")
_REVIEW = re.compile(r"강의평|후기|리뷰|평가|평점|별점")
_SWAP = re.compile(r"바꿔|바꾸|교체|변경|대신")
_TEAM = re.compile(r"팀\s*플|팀\s*프로젝트|조별")
_ADD = re.compile(r"넣어|넣고|포함|조합|이\s*중|시간표")
_YEAR = re.compile(r"([1-4])\s*학년")
_CREDITS = re.compile(r"(\d{1,2})\s*학점")
_COUNT = re.compile(r"(한|두|세|[1-3])\s*(?:과목|개)")
_COUNTS = {"한": 1, "두": 2, "세": 3, "1": 1, "2": 2, "3": 3}
_DAY_KO = {"MON": "월", "TUE": "화", "WED": "수", "THU": "목", "FRI": "금", "SAT": "토", "SUN": "일"}
_CODE = re.compile(r"\b[A-Z]{3}\d{4}\b", re.I)
_SHOWN = 5


def _profile_department(user_id: str) -> str:
    from app.features.timetable import service as tt_service

    return tt_service._profile(user_id).get("department") or "소프트웨어학과"


def _resolve(text: str, own: str | None = None) -> X.Resolution:
    """Departments a turn names. A stem-only hit ("경제학 원론") that is really a course name is not one."""
    res = X.resolve_departments(text, own)
    compact = re.sub(r"\s", "", text)
    if res.found and any(d not in compact for d in res.found):
        try:
            from app.agent.tools.catalog import mentions_course

            if mentions_course(text):
                res.found = [d for d in res.found if d in compact]
        except Exception:  # noqa: BLE001
            pass
    return res


_ADDITIVE = re.compile(r"도\s*(같이|함께|추가|넣|포함)|함께|추가|그리고|도\s*포함")


def _second_major(user_id: str) -> str | None:
    from app.features.timetable import store

    try:
        return store.get_status(user_id).get("secondMajor")
    except Exception:  # noqa: BLE001
        return None


def _label(user_id: str, dept: str) -> str:
    """'2전공' when the profile lists this department as the student's second major, else '타과'."""
    second = _second_major(user_id)
    return "2전공" if second and (second in dept or dept in second or X._stem(dept) in second) else "타과"


def _bare_review(text: str) -> bool:
    """A review request that names no course: it can only mean the courses already on screen."""
    if not _REVIEW.search(text) or _CODE.search(text):
        return False
    try:
        from app.agent.tools.catalog import mentions_course, mentions_course_prefix

        return not (mentions_course(text) or mentions_course_prefix(text))
    except Exception:  # noqa: BLE001 - catalog unreadable: still not a named course
        return True


class CrossMajorFlow:
    name = "cross_major"

    def __init__(self, service=None):
        self._service = service

    @property
    def service(self):
        if self._service is None:
            from app.features.timetable import service as tt_service

            self._service = tt_service.Service()
        return self._service

    def starts(self, text: str) -> bool:
        return bool(_COURSE.search(text) and _resolve(text).any) or _bare_review(text)

    # ---- routing ----------------------------------------------------------------------------------------------

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        reply = self._handle(ctx, text)
        if reply is not None:  # what this conversation just showed, for follow-ups in any flow (review questions)
            st = ctx.state
            ctx.shared["candidates"] = list(st.get("candidates") or [])
            ctx.shared.pop("selected", None)
            if st.get("plan"):
                ctx.shared["plan"] = {"id": st["plan"]["id"]}
        return reply

    def _handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        st = ctx.state
        own = _profile_department(ctx.user_id)
        res = _resolve(text, own)
        course_word = bool(_COURSE.search(text))
        if res.unknown and not catalog_source.available() and course_word:
            return self._no_catalog(res.unknown[0])  # no catalog = no department names to check against
        if (res.unknown or res.ambiguous) and (course_word or _ADD.search(text)):
            return self._unresolved(ctx, res)  # never fall back to the department of an earlier turn
        named = bool(res.found) and (course_word or bool(_ADD.search(text) or _ADDITIVE.search(text)))
        depts: list[str] = list(st.get("depts") or [])
        if not named and not depts:
            return self._no_context() if _bare_review(text) else None
        if not named and not (_REVIEW.search(text) or _SWAP.search(text) or _ADD.search(text)):
            return None  # an active conversation moved on ("오늘 일정 알려줘")
        _inherit(ctx.shared, st)
        if (m := _COUNT.search(text)) is not None:
            st["count"] = _COUNTS[m.group(1)]
        elif named:
            st.pop("count", None)
        _read_days(text, st)
        if (m := _YEAR.search(text)) is not None:
            st["year"] = int(m.group(1))
        if (m := _CREDITS.search(text)) is not None:
            st["credits"] = float(m.group(1))
            if ctx.shared.get("conditions"):
                ctx.shared["conditions"]["credits"] = st["credits"]
        if named:
            # the latest message replaces the earlier target; only an explicit addition keeps it
            new = res.found
            if depts and _ADDITIVE.search(text):
                new = [*depts, *[d for d in new if d not in depts]]
            if new != depts:
                st.update(depts=new, dept=new[-1], candidates=[], plan=None)
            st["notes"] = res.notes
            depts = new
        if not catalog_source.available():
            return self._no_catalog(depts[-1])
        groups = []
        for d in depts:
            found, listed = X.sections(d)
            groups.append((d, found, listed))
        missing = next((g for g in groups if not g[1]), None)
        if missing:
            return self._none(missing[0], missing[2], depts, own)
        target = (res.found[-1] if res.found and named else None) or st.get("dept") or depts[-1]
        tfound = next(g[1] for g in groups if g[0] == target)
        calls = {
            "llm": "none",
            "intent": "cross_major",
            "department": target,
            "departments": depts,
            "profileDepartment": own,
            "sections": {g[0]: {"listed": g[2], "scheduledMajor": len(g[1])} for g in groups},
            "tools": ["catalog.sections"],
        }
        if _SWAP.search(text) and _TEAM.search(text):
            return self._swap(ctx, target, tfound, calls)
        if _REVIEW.search(text) and not (named and _ADD.search(text)):
            return self._reviews(ctx, target, [c for g in groups for c in g[1]], text, calls)
        if st.get("credits") and (_ADD.search(text) or "위주" in text or "도 들" in text or "학점" in text):
            return self._plan(ctx, groups, own, calls)
        if len(groups) > 1:
            return self._explore_many(ctx, groups, own, calls)
        return self._explore(ctx, groups[0][0], own, groups[0][1], calls)

    # ---- answers ----------------------------------------------------------------------------------------------

    def _sources(self, reviews: bool = False) -> list[tuple[str, str]]:
        out = [("강의 카탈로그 2026-2 (실제)", catalog_source.real_source())]
        if reviews:
            out.append(("강의평 통계 (원문 미사용)", "data:review-stats"))
        return out

    def _no_context(self) -> FlowReply:
        text = (
            "이 대화에는 아직 보고 있던 강의 후보가 없어서 어떤 수업의 강의평인지 알 수 없어요.\n"
            "과목명이나 학수번호로 물어봐 주세요. (예: 관리회계 강의평, BIZ2021 후기)"
        )
        return FlowReply(text, "ask", [], None, {"llm": "none", "intent": "cross_major:reviews", "candidates": 0})

    def _no_catalog(self, dept: str) -> FlowReply:
        text = (
            f"강의 카탈로그가 연결되지 않아 {dept} 개설 분반을 확인할 수 없어요. "
            "다른 학과나 합성 자료로 대신 추천하지 않아요."
        )
        return FlowReply(text, "held", [], None, {"llm": "none", "intent": "cross_major", "catalog": "missing"})

    def _unresolved(self, ctx: FlowContext, res: X.Resolution) -> FlowReply:
        """The named department is not in the catalog (or is ambiguous): say so and ask; nothing is substituted."""
        if res.ambiguous:
            word, names = res.ambiguous[0]
            text = f"'{word}'이 어느 학과인지 확실하지 않아요. 후보: {', '.join(names)}. 어느 학과인지 알려 주세요."
            state = "department_ambiguous"
        else:
            word = res.unknown[0]
            near = res.suggestions.get(word) or []
            text = (
                f"'{word}'라는 학과를 2026-2 카탈로그의 학과명에서 찾지 못했어요."
                + (f" 비슷한 이름: {', '.join(near)}." if near else "")
                + "\n바꿀 수 있는 것: ① 학과명을 다시 알려 주기 ② 본전공 과목만으로 시간표 만들기 ③ 과목명·학수번호로 찾기\n"
                "다른 학과나 합성 과목으로 대신 채우지 않았어요."
            )
            state = "department_unknown"
        if ctx.state.get("depts"):
            text += f"\n(이 대화의 이전 대상 학과: {', '.join(ctx.state['depts'])} — 바꾸지 않았어요.)"
        calls = {"llm": "none", "intent": "cross_major", "state": state, "word": word}
        return FlowReply(text, "ask", self._sources(), None, calls)

    def _none(self, dept: str, listed: int, depts: list[str], own: str) -> FlowReply:
        scope = f"카탈로그 등재 {listed}개 중 시간이 확인된 전공 분반 0개" if listed else "등재 분반 0개"
        text = (
            f"현재 연결된 2026-2 카탈로그에서 {dept} 개설 분반을 확인하지 못했어요({scope}). "
            "다른 학과나 합성 자료로 대신 추천하지 않았어요.\n"
            "바꿀 수 있는 것: ① 다른 학과 고르기 ② 본전공 과목만으로 시간표 만들기 ③ 과목명·학수번호로 찾기"
        )
        calls = {
            "llm": "none", "intent": "cross_major", "state": "no_sections", "department": dept,
            "sections": {"listed": listed},
        }  # fmt: skip
        return FlowReply(text, "answered", self._sources(), None, calls)

    def _explore(self, ctx: FlowContext, dept: str, own: str, found: list, calls: dict) -> FlowReply:
        st = ctx.state
        year = st.get("year")
        picked, seen = [], set()
        for c in X.ordered(found, year):
            if c.code not in seen:
                seen.add(c.code)
                picked.append(c)
            if len(picked) == _SHOWN:
                break
        st["candidates"] = [c.course_id for c in picked]
        codes = len({c.code for c in found})
        head = (
            f"기준: 2026-2 실제 카탈로그 · 대상 학과 {dept}"
            + (f" (프로필 전공 {own} 대신 말씀하신 학과 기준)" if own != dept else "")
            + f"\n{dept} 개설 전공 분반 {len(found)}개({codes}과목)를 확인했어요."
            + (f" {year}학년 수준({year}000번대) 과목부터 보여 드려요." if year else "")
        )
        lines = [*(st.get("notes") or []), head]
        for c in picked:
            d = X.review_detail(c, found)
            chip = (
                f"후기 {d['n']}건"
                if d["scope"] == "same_professor"
                else ("다른 교수 후기만 있음" if d["scope"] == "other_professor" else "후기 미확보")
            )
            lines.append(
                f"- {c.name} ({c.code}-{c.section}) · {c.professor or '교수 미상'} · {X.times(c)} · "
                f"{c.credits:g}학점 · {X.RESTRICTION_UNKNOWN} · {chip}"
            )
        lines.append(X.RESTRICTION_NOTE)
        lines.append(commute.CAMPUS_NOTE)
        kept = [f"{year}학년" if year else None, f"{st['credits']:g}학점" if st.get("credits") else None]
        kept = [k for k in kept if k]
        if kept:
            lines.append(
                f"앞서 말한 조건({' · '.join(kept)})은 이어서 써요. "
                '"이 중 하나 넣어서 시간표 짜줘"라고 하면 본전공 위주로 조합해요.'
            )
        if st.get("plan"):
            lines.append(f"앞서 만든 조합: [자동설계에서 비교](/timetable?plans={st['plan']['ids']})")
        lines.append('후보의 강의평을 보려면 "강의평 보여줘"라고 해 주세요.')
        calls["candidates"] = len(picked)
        return FlowReply("\n".join(lines), "answered", self._sources(), None, calls)

    def _reviews(self, ctx: FlowContext, dept: str, found: list, text: str, calls: dict) -> FlowReply:
        st = ctx.state
        by_id = {c.course_id: c for c in found}
        cands = [by_id[i] for i in st.get("candidates") or [] if i in by_id]
        if not cands:
            text_out = (
                f"이 대화에서 아직 {dept} 후보를 보여 드리지 않아서 어떤 수업의 강의평인지 알 수 없어요. "
                f'"{dept} 수업 보여줘"라고 하거나 과목명·학수번호로 물어봐 주세요.'
            )
            return FlowReply(text_out, "ask", self._sources(), None, {**calls, "candidates": 0})
        compact = re.sub(r"\s", "", text)
        chosen = [c for c in cands if c.code.lower() in text.lower() or re.sub(r"\s", "", c.name) in compact]
        shown = chosen or cands
        in_plan = (st.get("plan") or {}).get("course")
        lines = [
            f"{'선택한 분반' if chosen else '앞서 본 ' + dept + ' 후보 ' + str(len(shown)) + '개'}의 강의평 근거예요. "
            "후기 원문은 쓰지 않고 통계만 써요."
        ]
        for c in shown:
            d = X.review_detail(c, found)
            mark = " · 지금 조합에 넣은 과목" if c.course_id == in_plan else ""
            lines.append(f"- **{c.name}** ({c.code}-{c.section}) · {c.professor or '교수 미상'}{mark}")
            lines.append(f"  {X.review_text(d)}")
        lines.append(
            "같은 과목·같은 교수 후기만 이 분반 근거로 써요. 다른 교수 후기는 과목 참고일 뿐이고, "
            "후기 미확보는 낮은 평가가 아니에요."
        )
        calls.update(intent="cross_major:reviews", candidates=len(shown), tools=["catalog.sections", "reviews.stats"])
        return FlowReply("\n".join(lines), "answered", self._sources(True), None, calls)

    def _explore_many(self, ctx: FlowContext, groups: list, own: str, calls: dict) -> FlowReply:
        parts, cands = [], []
        for dept, found, _listed in groups:
            sub = self._explore(ctx, dept, own, found, dict(calls))
            parts.append(sub.text.split("\n연결된 카탈로그에는")[0])
            cands += ctx.state.get("candidates") or []
        ctx.state["candidates"] = cands
        parts.append(X.RESTRICTION_NOTE)
        parts.append('후보의 강의평을 보려면 "강의평 보여줘"라고 해 주세요.')
        return FlowReply("\n\n".join(parts), "answered", self._sources(), None, {**calls, "candidates": len(cands)})

    def _plan(self, ctx: FlowContext, groups: list, own: str, calls: dict) -> FlowReply:
        st = ctx.state
        names = [g[0] for g in groups]
        label_of = {d: _label(ctx.user_id, d) for d in names}
        total = float(st["credits"])
        count = int(st.get("count") or 1) if len(groups) == 1 else 1
        free, avoid = tuple(st.get("free_days") or ()), tuple(st.get("avoid_slots") or ())
        days_off = "".join(f" · {_DAY_KO[d]}요일 공강" for d in free)
        credit_of = {d: count * Counter(c.credits for c in found).most_common(1)[0][0] for d, found, _ in groups}
        home_total = total - sum(credit_of.values())
        calls["intent"] = "cross_major:plan"
        joined = " · ".join(names)
        if home_total > 24:
            text = f"총 {total:g}학점은 한 학기 최대(24학점)를 넘어요. 총 학점을 줄여 알려 주세요."
            return FlowReply(text, "ask", self._sources(), None, {**calls, "state": "no_credit_room"})
        if home_total < 3:
            text = f"총 {total:g}학점에 {joined} 과목을 넣으면 본전공 학점이 남지 않아요. 총 학점을 늘리거나 학과를 줄여 알려 주세요."
            return FlowReply(text, "ask", self._sources(), None, {**calls, "state": "no_credit_room"})
        req = T.TimetableRequest(
            semester=SEMESTER,
            request="",
            conditions=T.Conditions(
                minCredits=home_total,
                maxCredits=home_total,
                freeDays=list(free),
                avoidSlots=[Slot(day=d, startPeriod=a, endPeriod=b) for d, a, b in avoid],
            ),
        )
        try:
            res = self.service.generate(ctx.user_id, req)
        except ApiError as exc:
            calls["generator"] = {"ran": True, "status": f"error:{exc.code}"}
            if exc.code == "VALIDATION_ERROR":
                return FlowReply(
                    "조합을 만들려면 통학인지 기숙사인지 알려 주세요.", "ask", self._sources(), None, calls
                )
            return FlowReply(f"본전공 후보를 만들지 못했어요({exc.message}).", "held", self._sources(), None, calls)
        if res.status != "ok" or not res.plans:
            calls.update(generator={"ran": True, "status": "infeasible"}, state="no_combination")
            text = (
                f"본전공 {home_total:g}학점 후보를 만들지 못해 {joined} 과목을 더한 조합도 만들 수 없어요.\n"
                "바꿀 수 있는 것: ① 총 학점 줄이기 ② 비우려는 요일·시간 풀기 ③ 학과 바꾸기"
            )
            return FlowReply(text, "answered", self._sources(), None, calls)
        home = self.service._pool(own, SEMESTER)[0]
        index = {c.course_id: c for c in home}
        every = {c.course_id: c for _, found, _ in groups for c in found}

        def days_of(p) -> list[str]:
            got = (every.get(x.courseId) or index.get(x.courseId) for x in p.courses)
            return commute.attendance_days([c for c in got if c])

        wanted_slots = [(dept, [c for c in found if _allowed(c, free, avoid)]) for dept, found, _ in groups] * count
        options: list[tuple[T.TimetablePlan, list]] = []
        used: set[tuple] = set()
        for plan in res.plans:
            base = X.base_courses(plan, index, lambda _i: None)
            picked, ok = [], True
            for _dept, found in wanted_slots:
                cand = next(
                    (c for c in X.ordered(found, st.get("year")) if c.code not in {p.code for p in picked}
                     and X.fits([*base, *picked], c) and (tuple(sorted([*(p.code for p in picked), c.code])) not in used)),
                    None,
                )  # fmt: skip
                if cand is None:
                    ok = False
                    break
                picked.append(cand)
            if not ok:
                continue
            used.add(tuple(sorted(c.code for c in picked)))
            out = plan
            for (dept, _f), cand in zip(wanted_slots, picked, strict=True):
                reason = (
                    f"{sum(c.credits for c in out.courses) + cand.credits:g}학점 · 본전공 위주 + {dept} {cand.name}"
                )
                out = X.add_course(ctx.user_id, out, SEMESTER, cand, dept, reason, label_of[dept])
            options.append((out, picked))
            if len(options) == 2:
                break
        # verify the final plans before showing them: every asked department present, credits, no overlap
        verified = []
        for out, picked in options:
            lines = {c.category.split(" · ")[-1] for c in out.courses if c.category.startswith(("타과", "2전공"))}
            final = X.base_courses(out, {**index, **every}, lambda _i: None)
            if (
                set(names) <= lines
                and abs(out.totalCredits - total) < 1e-6
                and X.verify_plan(final, 0, 99).valid
                and all(_allowed(c, free, avoid) for c in final)
            ):
                verified.append((out, picked))
        calls["generator"] = {"ran": True, "status": "ok", "plans": len(res.plans)}
        calls["candidates"] = {"fitting": len(options), "verified": len(verified)}
        if not verified:
            calls["state"] = "no_combination"
            text = (
                f"본전공 {home_total:g}학점 후보는 있지만, {joined} {f'{count}과목' if count > 1 else '분반'}을 시간 겹침 없이 "
                f"모두 넣은 {total:g}학점{days_off} 조합은 찾지 못했어요. 분반은 있어요.\n"
                f"바꿀 수 있는 것: ① 총 학점 줄이기 ② 비우려는 요일·시간 풀기 ③ 학과를 하나만 고르기 "
                f'④ "{names[-1]} 수업 보여줘"로 개설 분반부터 보기'
            )
            return FlowReply(text, "answered", self._sources(), None, calls)
        options = verified
        if commute.commute_minutes(ctx.user_id)[0] == "commute":  # commuters: fewer attendance days first (stable)
            options = sorted(
                options,
                key=lambda o: len(days_of(o[0])),
            )
        previous = tuple((ctx.shared.get("conditions") or {}).get("codes") or ())
        if previous:  # keep as much of the timetable the student was just looking at as possible
            had = {code for code, _ in previous}
            options = sorted(options, key=lambda o: -len(had & {c.courseCode for c in o[0].courses}))
        st["candidates"] = [c.course_id for _, picked in options for c in picked]
        st["plan"] = {
            "ids": ",".join(str(p.timetableId) for p, _ in options),
            "id": options[0][0].timetableId,
            "course": options[0][1][-1].course_id,
            "courses": {
                d: options[0][1][min(i + count - 1, len(options[0][1]) - 1)].course_id for i, d in enumerate(names)
            },
        }
        year = st.get("year")
        lines = []
        for note in st.get("notes") or []:
            lines.append(note)
        lines += [
            f"기준: 2026-2 실제 카탈로그 · {f'{year}학년 · ' if year else ''}본전공 위주 · 총 {total:g}학점{days_off} · {joined} {f'{count}과목' if count > 1 else '과목'} 포함",
            f"본전공 {home_total:g}학점 후보에 {joined} 전공 분반에서 시간이 겹치지 않는 과목을 "
            f"{f'{count}개' if count > 1 else '하나씩'} 넣은 안 {len(options)}개예요.",
        ]
        if previous:
            now = {c.courseCode for c in options[0][0].courses}
            kept = [name for code, name in previous if code in now]
            gone = [name for code, name in previous if code not in now]
            lines.append(f"앞의 1안에서 유지: {', '.join(kept) or '없음'} · 빠진 과목: {', '.join(gone) or '없음'}")
        for i, (plan, picked_now) in enumerate(options, 1):
            by_kind = Counter()
            for c in plan.courses:
                by_kind[X.kind(c.category, c.courseCode)] += c.credits
            parts = " · ".join(f"{k} {by_kind[k]:g}" for k in ("본전공", "2전공", "타과", "교양") if by_kind[k])
            plan_courses = [every.get(c.courseId) or index.get(c.courseId) for c in plan.courses]
            days = commute.attendance_days([c for c in plan_courses if c])
            lines.append(f"{i}안 · {commute.summary(plan.totalCredits, joined, days)} ({parts})")
            note = commute.basis(ctx.user_id, days)
            if note:
                lines.append(f"  {note}")
                fewest = min(len(days_of(o[0])) for o in options)
                if len(options) > 1 and len(days) > fewest:
                    lines.append(f"  다른 안보다 등교 {len(days) - fewest}일 많아요.")
                elif len(options) > 1 and len(days) == fewest and any(len(days_of(o[0])) > fewest for o in options):
                    lines.append("  등교 일수가 가장 적은 안이에요.")
            if i == 1:
                lines += _day_rows(plan, plan_courses, {c.course_id for c in picked_now})
            for c in plan.courses:
                k = X.kind(c.category, c.courseCode)
                course = every.get(c.courseId) or index.get(c.courseId)
                when = X.times(course) if course else ""
                d = X.review_detail(course, [*every.values(), *home]) if course else None
                chip = (
                    f"후기 {d['n']}건" if d and d["scope"] == "same_professor"
                    else "다른 교수 후기만 있음" if d and d["scope"] == "other_professor" else "후기 미확보"
                )  # fmt: skip
                extra = f" · {X.RESTRICTION_UNKNOWN}" if k in ("타과", "2전공") else ""
                lines.append(
                    f"- [{k}] {c.courseName} ({c.courseCode}-{c.section}) · {when} · {c.credits:g}학점{extra} · {chip}"
                    f" · [강의평 보기](/timetable?plans={plan.timetableId}&course={c.courseId})"
                )
        empty = "".join(f" · {_DAY_KO[d]}요일 비어 있음" for d in free)
        lines.append(
            f"코드 검증: 요청 학과 과목 포함 · 총학점 일치 · 시간 겹침 없음 · 모든 분반 2026-2 카탈로그 확인{empty}"
        )
        if "2전공" in label_of.values():
            lines.append(
                "프로필에 2전공으로 등록된 학과예요. 이 분반의 수강 가능 여부는 카탈로그에 제한 정보가 없어 미확인이에요."
            )
        lines.append(X.RESTRICTION_NOTE)
        lines.append(X.GRADUATION_NOTE)
        lines.append(
            f"[자동설계에서 비교](/timetable?plans={st['plan']['ids']}) · 과목 칸을 누르면 강의평 근거를 볼 수 있어요. "
            f'다음으로 "{names[-1]} 수업 더 보여줘", "강의평 보여줘", "팀플 적은 {names[-1]} 수업으로 바꿔줘"라고 할 수 있어요.'
        )
        return FlowReply("\n".join(lines), "answered", self._sources(), None, calls)

    def _swap(self, ctx: FlowContext, dept: str, found: list, calls: dict) -> FlowReply:
        from app.features.timetable import review_swap

        st = ctx.state
        calls.update(intent="cross_major:swap", tools=["catalog.sections", "reviews.stats", "timetable.verifier"])
        plan_ref = st.get("plan")
        if not plan_ref:
            text = (
                f"이 대화에는 아직 {dept} 과목을 넣은 시간표가 없어요. "
                f'먼저 "{dept} 과목 넣어서 18학점 시간표 짜줘"처럼 말해 주세요.'
            )
            return FlowReply(text, "ask", self._sources(), None, calls)
        plan, _semester = review_swap._load(ctx.user_id, int(plan_ref["id"]))
        by_id = {c.course_id: c for c in found}
        cur_id = (plan_ref.get("courses") or {}).get(dept) or plan_ref["course"]
        current = by_id.get(cur_id)
        own = _profile_department(ctx.user_id)
        index = {c.course_id: c for c in self.service._pool(own, SEMESTER)[0]}
        base = [c for c in X.base_courses(plan, index, by_id.get) if c.course_id != cur_id]
        if current is None:
            return FlowReply(
                "지금 조합의 타과 과목을 카탈로그에서 다시 찾지 못했어요.", "held", self._sources(), None, calls
            )
        now = X.review_detail(current, found)
        now_share = X.team_share(now)
        if now_share is None:
            text = (
                f"지금 넣은 {current.name}({current.code}-{current.section})은 {X.team_text(now)}라서 "
                "팀플이 더 적은 분반과 비교할 수 없어요. 과목을 바꾸지 않았어요."
            )
            return FlowReply(text, "answered", self._sources(True), None, calls)
        options = []
        for cand in X.ordered(found, st.get("year")):
            if cand.course_id == current.course_id or not X.fits(base, cand):
                continue
            d = X.review_detail(cand, found)
            share = X.team_share(d)
            if share is not None and share < now_share:
                options.append((share, cand, d))
        calls["candidates"] = {"deptSections": len(found), "comparableLower": len(options)}
        if not options:
            text = (
                f"지금 조합의 {current.name}({X.team_text(now)})보다 팀 프로젝트 언급이 적고 시간이 겹치지 않는 "
                f"{dept} 분반을 찾지 못했어요. 후기 5건 미만이거나 다른 교수 후기만 있는 분반은 비교에서 뺐어요."
            )
            return FlowReply(text, "answered", self._sources(True), None, calls)
        options.sort(key=lambda o: (o[0], -o[2]["n"], o[1].code))
        _share, new, new_d = options[0]
        reason = f"{plan.totalCredits - current.credits + new.credits:g}학점 · {dept} {current.name} → {new.name} (팀플 언급 적은 분반)"
        out = X.replace_course(
            ctx.user_id, plan, SEMESTER, current.course_id, new, dept, reason, _label(ctx.user_id, dept)
        )
        picked = {**(plan_ref.get("courses") or {}), dept: new.course_id}
        st["plan"] = {"ids": str(out.timetableId), "id": out.timetableId, "course": new.course_id, "courses": picked}
        st["candidates"] = [new.course_id, current.course_id]
        delta = new.credits - current.credits
        lines = [
            f"{dept} 과목을 팀 프로젝트 언급이 더 적은 분반으로 바꿨어요.",
            f"- 교체 전: {current.name} ({current.code}-{current.section}) · {current.professor or '교수 미상'} · {X.times(current)} · {X.team_text(now)}",
            f"- 교체 후: {new.name} ({new.code}-{new.section}) · {new.professor or '교수 미상'} · {X.times(new)} · {X.team_text(new_d)}",
            f"- 근거(교체 후): {X.review_text(new_d)}",
            f"- 시간 충돌: 없음(코드 검증) · 학점: {plan.totalCredits:g} → {out.totalCredits:g}"
            + (f" ({delta:+g})" if delta else " (변화 없음)"),
            f"- {X.RESTRICTION_UNKNOWN}: 수강신청 전에 학과 공지나 수강편람에서 확인해 주세요.",
            f"비교 대상 {len(options)}개 중 팀 프로젝트 언급 비율이 가장 낮은 분반이에요. "
            "후기 5건 미만이거나 다른 교수 후기만 있는 분반은 비교에서 뺐어요.",
            f"[바뀐 시간표 보기](/timetable?plans={out.timetableId})",
        ]
        return FlowReply("\n".join(lines), "answered", self._sources(True), None, calls)


def _inherit(shared: dict, st: dict) -> None:
    """Conditions told to the timetable planner in this conversation apply here too."""
    told = shared.get("conditions") or {}
    for key in ("credits", "year", "free_days", "avoid_slots"):
        if told.get(key):
            st[key] = told[key]


def _read_days(text: str, st: dict) -> None:
    from app.features.timetable import chat_plan

    delta = chat_plan._rule_delta(text)
    if delta.free_clear:
        st["free_days"] = ()
    days = [d for d in (st.get("free_days") or ()) if d not in delta.free_remove]
    st["free_days"] = tuple(dict.fromkeys([*days, *delta.free_add]))
    if delta.avoid_add:
        st["avoid_slots"] = tuple(dict.fromkeys([*(st.get("avoid_slots") or ()), *delta.avoid_add]))


def _allowed(course, free: tuple[str, ...], avoid: tuple[tuple[str, int, int], ...]) -> bool:
    return not any(
        day in free or any(day == d and start <= b and a <= end for d, a, b in avoid)
        for day, start, end in course.schedule
    )


def _day_rows(plan, courses: list, wanted: set[str]) -> list[str]:
    """First plan as a compact weekly grid, one row per attendance day (reads well on a phone); requested = ★."""
    by_day: dict[str, list[tuple[int, str]]] = {}
    for line, course in zip(plan.courses, courses, strict=False):
        if course is None:
            continue
        mark = "★" if line.courseId in wanted else ""
        for d, s, e in course.times or ():
            by_day.setdefault(d.upper()[:3], []).append(
                (s, f"{mark}{line.courseName} {s // 60:02d}:{s % 60:02d}-{e // 60:02d}:{e % 60:02d}")
            )
    rows = ["주간표(★ 요청한 학과 과목):"]
    for d in commute.attendance_days(courses and [c for c in courses if c]):
        items = " / ".join(t for _s, t in sorted(by_day.get(d, [])))
        rows.append(f"  {commute._KO.get(d, d)} {items}")
    return rows
