"""Flow F: remaining graduation requirements -> next-term priorities -> timetable with the chosen course.

Every number comes from the department rule (config/graduation/rules.yaml, official sources listed there) and the
student's registered transcript, computed by code (features/timetable/graduation.py, CON-005). The LLM is not used
here: the timetable hand-off reuses the timetable flow, whose condition reading may use it.
"""

from __future__ import annotations

import re
from datetime import date

from app.features.timetable import graduation as G

from .base import FlowContext, FlowReply
from .timetable import TimetableFlow

_START = re.compile(r"졸업.{0,12}(학점|요건|남았|남은|몇|까지|조건|기준)|몇\s*학점\s*(더|남)|남은\s*학점")
_PRIORITY = re.compile(
    r"다음\s*학기|뭘\s*먼저|뭐\s*먼저|뭐부터|무엇부터|먼저\s*들|우선|어떤\s*과목|뭘\s*들어|뭐\s*들어"
)
_PLAN = re.compile(r"짜\s*줘|짜줘|짜\s*봐|만들어|시간표|넣고|넣어|포함")
_THAT = re.compile(r"그\s*과목|그거|그걸|그것")
_YEAR = re.compile(r"(20\d{2}|\d{2})\s*학번")
_TRANSCRIPT_PAGE = ("시간표 화면 · 이수 내역 등록", "app:/timetable")
_SEMESTER_WITH_DATA = "2026-2"  # the only term with a real catalog (catalog_source)
_DAY_KO = dict(zip(("MON", "TUE", "WED", "THU", "FRI"), "월화수목금", strict=True))


def _fmt(x: float) -> str:
    return f"{x:g}"


def _next_term(today: date) -> tuple[int, int]:
    return (today.year + 1, 1) if today.month >= 7 else (today.year, 2)


def _profile(user_id: str) -> dict:
    from app.features.timetable import service as tt

    return dict(tt._profile(user_id) or {})


def _rows(user_id: str) -> list[dict]:
    from app.features.timetable import service as tt

    return list(tt._completed(user_id) or [])


def _rule(user_id: str, department: str, year: int):
    from app.features.timetable import service as tt

    return tt.student_rule(user_id, department, year)


def _second_major(user_id: str) -> str | None:
    from app.features.timetable import store

    return (store.get_status(user_id) or {}).get("secondMajor")


def _offered(department: str) -> dict[str, list] | None:
    """code -> sections in the real catalog (2026-2), or None when no catalog is loaded."""
    from app.features.timetable import catalog_source

    if not catalog_source.available():
        return None
    pool = catalog_source.load_pool(department)
    if pool is None:
        return None
    out: dict[str, list] = {}
    for course in pool.courses:
        out.setdefault(course.code, []).append(course)
    return out


def _sections_label(sections: list) -> str:
    if not sections:
        return "2026-2 개설 기록 없음"
    days = sorted(
        {_DAY_KO.get(d, d) for c in sections for d, _s, _e in c.schedule},
        key=lambda d: "월화수목금토일".find(d),
    )
    return f"2026-2 개설 {len(sections)}개 분반({'·'.join(days)})"


class GraduationFlow:
    name = "graduation"

    def __init__(self, timetable: TimetableFlow | None = None):
        self.timetable = timetable or TimetableFlow()

    def starts(self, text: str) -> bool:
        return bool(_START.search(text))

    # ---------- dispatch ----------
    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        st = ctx.state
        if self.starts(text):
            return self._remaining(ctx, text)
        if not ctx.active or "summary" not in st:
            return None
        if st.get("handed_off"):  # timetable follow-ups ("월요일 오전도 빼줘") keep the same plan conversation
            reply = self.timetable.handle(ctx, text)
            return self._with_requirements(ctx, reply) if reply is not None else None
        if st.get("awaiting") == "pick":
            return self._plan(ctx, text, picking=True)
        if _PLAN.search(text) and ("학점" in text or _THAT.search(text) or "교양" in text or "전공" in text):
            return self._plan(ctx, text)
        if _PRIORITY.search(text):
            return self._priorities(ctx)
        return None

    # ---------- turn 1: what is left ----------
    def _remaining(self, ctx: FlowContext, text: str) -> FlowReply:
        st = ctx.state
        profile = _profile(ctx.user_id)
        department = profile.get("department") or st.get("department")
        year = profile.get("admissionYear") or st.get("year")
        m = _YEAR.search(text)
        if m:
            year = int(m.group(1)) if len(m.group(1)) == 4 else 2000 + int(m.group(1))
        for name in G.departments_with_rules():
            if name in text:
                department = name
        st.update(department=department, year=year)
        missing = [label for label, value in (("입학년도(학번)", year), ("학과", department)) if not value]
        calls = {"llm": "none", "tools": ["profile"]}
        if missing:
            return FlowReply(
                f'적용할 졸업 규정을 고르려면 {"와 ".join(missing)}가 필요해요. 예: "2025학번 소프트웨어학과"',
                "ask",
                calls=calls,
            )
        year = int(year)
        rule = _rule(ctx.user_id, department, year)
        calls["tools"].append("graduation.rules")
        if rule is None:
            have = ", ".join(G.departments_with_rules())
            return FlowReply(
                f"{year}학번 {department}의 졸업 규정을 아직 갖고 있지 않아 계산하지 않았어요. "
                f"규정이 정리된 학과: {have}.",
                "held",
                calls=calls,
            )
        rows = _rows(ctx.user_id)
        calls["tools"].append("transcript")
        if not rows:
            return FlowReply(
                "등록된 이수 내역이 없어 남은 학점을 계산할 수 없어요. "
                "시간표 화면에서 성적표(GLS 이수 과목)를 등록한 뒤 다시 물어봐 주세요 [1].",
                "held",
                sources=[_TRANSCRIPT_PAGE],
                calls=calls,
            )
        text_out, summary = _summary(rule, rows, department, year, _second_major(ctx.user_id))
        st.update(summary=summary, handed_off=False, awaiting=None)
        sources = [
            (f"졸업 규정: {rule.label}", rule.source_url or "rules:graduation"),
            ("내 이수 내역", "app:/timetable"),
        ]
        return FlowReply(text_out, "answered", sources=sources, calls=calls)

    # ---------- turn 2: what first ----------
    def _priorities(self, ctx: FlowContext) -> FlowReply:
        st = ctx.state
        summary = st["summary"]
        rule = _rule(ctx.user_id, st["department"], st["year"])
        rows = _rows(ctx.user_id)
        codes = {r["courseCode"] for r in rows}
        offered = _offered(st["department"])
        ny, nt = _next_term(ctx.today)
        term_key = f"{ny - int(st['year']) + 1}-{nt}"
        order = list(rule.recommended)  # "1-1", "1-2", ...
        term_of = {code: t for t in order for code in rule.recommended[t]}
        items: list[tuple[str, str, str]] = []  # (code, name, reason)
        for code in sorted(
            G.missing_required(rule, codes), key=lambda c: (order.index(term_of[c]) if c in term_of else 99, c)
        ):
            when = f" · 학과 로드맵 {term_of[code]}학기 권장" if code in term_of else ""
            items.append((code, _name(rule, code, offered), f"졸업 필수과목{when}"))

        for t in order:
            if order.index(t) > (order.index(term_key) if term_key in order else len(order)):
                break
            for code in rule.recommended[t]:
                if code not in codes and code not in {c for c, _n, _r in items}:
                    items.append((code, _name(rule, code, offered), f"학과 로드맵 {t}학기 권장 과목"))
        shown = items[:6]
        required = [(c, n) for c, n, r in shown if r.startswith("졸업 필수과목")]
        st.update(priorities=[(c, n) for c, n, _r in shown], required=required, awaiting=None)
        if not shown:
            head = "남은 필수과목과 로드맵 권장 과목은 없어요. 아래 영역 학점을 채우는 순서로 들으면 돼요."
        else:
            first = shown[0]
            head = f"**다음 학기({ny}-{nt})에는 {_label(first[0], first[1])}부터 들으세요.** {first[2]}이라 먼저 채워야 해요."
        lines = [head, ""]
        if shown:
            lines += ["| 순위 | 과목 | 이유 | 개설 |", "|---|---|---|---|"]
            for i, (code, name, why) in enumerate(shown, 1):
                lines.append(
                    f"| {i} | {_label(code, name)} | {why} | "
                    f"{_sections_label(offered.get(code, [])) if offered is not None else '카탈로그 없음'} |"
                )
        choices = G.missing_choices(rule, codes)
        if choices:
            lines.append("")
            lines.append("함께 챙길 선택 필수: " + " / ".join(c.label for c in choices))
        ge = [f"{k} {_fmt(v)}학점" for k, v in summary["gaps"] if G._is_ge_key(k)]
        if ge:
            lines.append("교양은 영역 단위로 채우면 돼요: " + ", ".join(ge) + ".")
        lines.append("")
        lines.append(
            f"{ny}-{nt}학기 개설 자료는 아직 없어요. 표의 개설 여부는 2026-2학기 기록(참고)이고, "
            "선수과목은 규정과 카탈로그에 표시된 것이 없어 확인된 제한은 없어요."
        )
        if len(required) > 1:
            lines.append(
                '시간표에 넣을 과목을 하나 정해 "알고리즘개론은 꼭 넣고 교양 위주로 15학점 짜줘"처럼 말해 주세요.'
            )
        else:
            lines.append('"그 과목은 꼭 넣고 교양 위주로 15학점 짜줘"처럼 말하면 시간표로 이어서 만들어요.')
        sources = [
            (f"졸업 규정: {rule.label}", rule.source_url or "rules:graduation"),
            ("2026-2 강의 카탈로그", "real:catalog-2026-2"),
        ]
        return FlowReply(
            "\n".join(lines),
            "answered",
            sources=sources,
            calls={"llm": "none", "tools": ["graduation.rules", "transcript", "catalog"]},
        )

    # ---------- turn 3: hand off to the timetable generator ----------
    def _plan(self, ctx: FlowContext, text: str, picking: bool = False) -> FlowReply:
        st = ctx.state
        candidates = st.get("priorities") or []
        if not candidates:
            st["priorities"] = []
            prio = self._priorities(ctx)  # "그 과목" needs a recommendation first
            prio.text = "먼저 어떤 과목부터 들으면 좋을지 정리했어요.\n\n" + prio.text
            return prio
        named = [
            (c, n)
            for c, n in candidates
            if c in text.upper() or n in text or n.replace(" ", "") in text.replace(" ", "")
        ]
        chosen = None
        if len(named) == 1:
            chosen = named[0]
        elif not named and not picking and _THAT.search(text):
            pool = st.get("required") or candidates
            chosen = pool[0] if len(pool) == 1 else None
        if chosen is None:
            pool = named or st.get("required") or candidates[:3]
            if not picking:
                st["pending"] = text  # the timetable conditions said with "그 과목"
            st["awaiting"] = "pick"
            ny, nt = _next_term(ctx.today)
            options = " / ".join(f"{n}({c})" for c, n in pool[:4])
            return FlowReply(
                f"어느 과목을 꼭 넣을까요? {options}\n"
                f"고르시면 {_SEMESTER_WITH_DATA}학기 개설 강좌를 기준으로 만들어요 ({ny}-{nt}학기 개설 자료가 아직 없어요).",
                "ask",
                calls={"llm": "none", "tools": []},
            )
        conditions = ((st.get("pending") or "") + " " + text).strip() if picking else text
        st.update(awaiting=None, pending=None, handed_off=True, chosen=chosen)
        self.timetable.planner.prime(ctx.user_id, ctx.session_id, required=(chosen,))
        reply = self.timetable.handle(ctx, conditions)
        if reply is None:  # the planner needs a condition it could not read: ask like it would
            reply = self.timetable.handle(ctx, "시간표 짜줘")
        return self._with_requirements(ctx, reply, consent=True)

    def _with_requirements(self, ctx: FlowContext, reply: FlowReply, consent: bool = False) -> FlowReply:
        st = ctx.state
        chosen = st.get("chosen")
        lines = [reply.text]
        if consent:
            lines.insert(
                0,
                f"{chosen[1]}({chosen[0]})을 필수로 넣고, {_SEMESTER_WITH_DATA}학기 개설 강좌 기준으로 만들었어요 "
                "(다음 학기 개설 자료가 나오면 분반·시간이 달라질 수 있어요).",
            )
        best = self.timetable.planner.last_plan(ctx.user_id, ctx.session_id)
        if best and reply.status == "answered":
            rule = _rule(ctx.user_id, st["department"], st["year"])
            gaps = dict(st["summary"]["gaps"])
            filled: dict[str, float] = {}
            for course in best.courses:
                for key in gaps:
                    if key != "전공" and rule.counts(key, course.category):
                        filled[key] = filled.get(key, 0) + course.credits
            parts = [f"{k} {_fmt(min(v, gaps[k]))}/{_fmt(gaps[k])}학점" for k, v in filled.items()]
            done = [f"필수과목 {chosen[1]}({chosen[0]}) 포함"] if chosen else []
            lines.append("이 계획(1안)이 채우는 요건: " + " · ".join(done + parts) + ".")
        reply.text = "\n".join(lines)
        reply.calls.setdefault("tools", []).append("graduation.rules")
        return reply


def _label(code: str, name: str) -> str:
    return code if name == code else f"{name}({code})"


def _name(rule, code: str, offered: dict | None) -> str:
    if code in rule.course_names:
        return rule.course_names[code]
    if offered and offered.get(code):
        return offered[code][0].name
    return code


def _summary(rule, rows: list[dict], department: str, year: int, second_major: str | None) -> tuple[str, dict]:
    earned = sum(float(r["credits"]) for r in rows)
    total = rule.total_credits
    done = G.completed_totals(rule, rows)
    gaps = [(k, need - done.get(k, 0.0)) for k, need in rule.category_credits.items() if done.get(k, 0.0) < need]
    unclassified = [r for r in rows if not any(rule.counts_row(k, r) for k in rule.category_credits)]
    codes = {r["courseCode"] for r in rows}
    lines = []
    if total:
        remain = max(0.0, total - earned)
        lines.append(
            f"**{year}학번 {department} 기준, 졸업까지 총 {_fmt(remain)}학점 남았어요.** "
            f"(졸업학점 {_fmt(total)} 중 {_fmt(earned)}학점 이수, 이수 과목 {len(rows)}개) [1]"
        )
    else:
        lines.append(
            f"**{year}학번 {department}의 졸업학점 총계는 규정에서 확인하지 못했어요.** 이수 {_fmt(earned)}학점. [1]"
        )
    lines += ["", "**영역별 미충족 요건**"]
    if gaps:
        lines += ["| 영역 | 기준 | 이수 | 부족 |", "|---|---|---|---|"]
        for key, gap in gaps:
            label = "전공 합계(코어·심화·실험실습 포함)" if key == "전공" else key
            lines.append(f"| {label} | {_fmt(rule.category_credits[key])} | {_fmt(done.get(key, 0.0))} | {_fmt(gap)} |")
        lines.append(
            "영역별 부족분은 따로 채워야 하는 기준이에요. 한 과목이 여러 기준에 함께 인정될 수 있어(예: 전공코어는 전공 합계에도 들어감) "
            "부족분을 더해 총 잔여학점으로 보지 않았어요."
        )
    else:
        lines.append("- 영역별 학점 기준은 모두 채웠어요.")
    lines += ["", "**학점과 별도로 충족해야 하는 요건**"]
    missing = G.missing_required(rule, codes)
    if missing:
        lines.append("- 남은 필수과목: " + ", ".join(G.course_label(rule, c) for c in missing))
    for choice in G.missing_choices(rule, codes):
        lines.append(f"- 선택 필수: {choice.label} (지금 {choice.taken(codes)}과목)")
    for check in rule.checks:
        lines.append(f"- 직접 확인: {check}")
    pending = list(rule.unverified)
    if unclassified:
        pending.append(
            "분류를 확인하지 못한 이수 과목: "
            + ", ".join(
                f"{r.get('courseName') or r['courseCode']}({_fmt(float(r['credits']))}학점)" for r in unclassified
            )
            + " — 총 이수학점에만 넣고 어느 영역에도 넣지 않았어요"
        )
    general_major = [r for r in rows if (r.get("category") or "") == "전공"]
    if general_major:
        pending.append(
            "전공 세부 구분(코어·심화)을 확인하지 못한 과목: "
            + ", ".join(
                f"{r.get('courseName') or r['courseCode']}({_fmt(float(r['credits']))}학점)" for r in general_major
            )
            + " — 전공 합계에만 넣었어요"
        )
    if not second_major:
        pending.append(
            "복수전공 정보가 없어 단일전공 기준으로 계산했어요 (복수전공이면 전공 기준과 중복 인정이 달라져요)"
        )
    if pending:
        lines += ["", "**미확정**"] + [f"- {p}" for p in pending]
    lines += [
        "",
        f'적용 규정: {year}학번 {department} · {rule.label} [1]. 다음으로 "그럼 다음 학기에 뭘 먼저 들어야 해?"라고 물어보세요.',
    ]
    summary = {
        "earned": earned,
        "total": total,
        "gaps": gaps,
        "missing": list(missing),
        "unclassified": len(unclassified),
    }
    return "\n".join(lines), summary
