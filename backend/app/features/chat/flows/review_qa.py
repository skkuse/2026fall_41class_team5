"""Flow R: questions about a course's reviews ("시험 형태는?", "과제 많아?", "두 과목 중 과제 덜한 건?", "과제 덜한 분반으로
바꿔줘") in Ask Campus (beta, rules only; evidence from features/timetable/review_topics, counts only).

- The course comes from the message (code, code-section, name [+ professor / section]), from "이 과목에 질문" (the
  question text carries name, code-section and professor), or from the candidates this conversation just showed
  (`ctx.shared["candidates"]`, set by the timetable and cross-major flows). More than one possible course and no way
  to tell -> a numbered choice list; the next turn answers it. Nothing is guessed.
- Answer shape: 결론 -> 후기 근거와 학기 -> 의견 차이·확인 범위. Counts and semesters are read, not written by hand.
- Only same-course, same-professor reviews are evidence; another professor's count is a course reference. "언급 없음"
  is never "없다/적다". No official syllabus is linked, which is said.
- A swap is proposed first (time, credits, evidence differences) and applied only after the student picks one.
"""

from __future__ import annotations

import re

from app.errors import ApiError
from app.features.timetable import cross_major as X
from app.features.timetable import review_swap, review_topics

from .base import FlowContext, FlowReply

_CODE = re.compile(r"\b([A-Z]{3}\d{4})(?:-(\w{1,3}))?\b", re.I)
_TOPICS = {
    "exam": re.compile(r"시험|중간고사|기말고사|서술형|객관식|오픈북|퀴즈"),
    "assignment": re.compile(r"과제|레포트|리포트"),
    "team_project": re.compile(r"팀\s*플|팀\s*프로젝트|조모임|조별"),
    "attendance": re.compile(r"출석|출결"),
    "method": re.compile(r"수업\s*방식|진행\s*방식|강의\s*방식|온라인|녹화|실습|토론|발표"),
}
_GENERAL = re.compile(r"강의평|후기|리뷰|평가|평점")
_REF = re.compile(r"그\s*(수업|과목|분반|강의)|이\s*(수업|과목|분반|강의)|그거|이거|위\s*(과목|수업)")
_COMPARE = re.compile(
    r"둘\s*중|두\s*(과목|수업|개)|둘\s*다|어느\s*(게|쪽|과목|수업)|비교|누가\s*더|뭐가\s*더|더\s*(덜|적|많)"
)
_SWAP = re.compile(r"바꿔|바꾸|교체|대신|변경")
_LESS = re.compile(r"덜|적은|적게|가벼|부담\s*(적|없)")
_PICK = re.compile(r"^\s*(?:(\d)\s*번|(\d)\s*$)|(첫|두|세)\s*번째")
_APPLY = re.compile(r"반영|적용|그걸로|그걸\s*로|바꿔\s*줘|해\s*줘|응|네|좋아")
_MAX_CHOICES = 6
_BAD_FOLLOWUP_WORDS = ("오늘", "일정", "공지", "장학", "동아리")


def _compact(text: str) -> str:
    return re.sub(r"\s", "", text or "").lower()


def _topic_of(text: str) -> str | None:
    return next((k for k, rx in _TOPICS.items() if rx.search(text)), None)


def _eul(word: str) -> str:
    """을/를 by the last syllable: 시험을, 과제를."""
    last = ord(word[-1]) - 0xAC00 if word else 0
    return word + ("를" if 0 <= last < 11172 and last % 28 == 0 else "을")


def _norm(name: str | None) -> str:
    return re.sub(r"[\s\-_·.,!?()]+", "", name or "").lower()


def _open_plan(ctx: FlowContext) -> tuple[int | None, set[str]]:
    """The timetable this conversation shows: its id and section ids (the in-chat review panel opens from it)."""
    try:
        plan_id = int(ctx.shared["plan"]["id"])
        plan, _ = review_swap._load(ctx.user_id, plan_id)
    except (ApiError, KeyError, TypeError, ValueError):
        return None, set()
    return plan_id, {c.courseId for c in plan.courses}


class ReviewQAFlow:
    name = "review_qa"

    def __init__(self, service=None):
        self._service = service

    @property
    def service(self):
        if self._service is None:
            from app.features.timetable import service as tt_service

            self._service = tt_service.Service()
        return self._service

    # ---- course resolution ------------------------------------------------------------------------------------

    def _pool(self) -> list:
        return review_swap.catalog_sections()

    def _named(self, text: str, pool: list) -> list:
        """Sections the message names by code or by full course name (professor / section narrow them)."""
        found: list = []
        for m in _CODE.finditer(text):
            code, sec = m.group(1).upper(), m.group(2)
            hits = [c for c in pool if c.code == code and (not sec or str(c.section).lower() == sec.lower())]
            found += hits
        if not found:
            compact = _compact(text)
            names = {}
            for c in pool:
                n = _norm(c.name)
                if len(n) >= 3 and n in compact:
                    names.setdefault(n, []).append(c)
            if names:
                longest = max(names, key=len)
                found = names[longest]
        if not found:
            return []
        prof = [c for c in found if c.professor and c.professor in text]
        found = prof or found
        sec = re.search(r"(\d{1,2})\s*분반", text)
        if sec:
            found = [c for c in found if str(c.section).lstrip("0") == sec.group(1).lstrip("0")] or found
        return found

    def _by_ids(self, ids: list[str], pool: list) -> list:
        by_id = {c.course_id: c for c in pool}
        return [by_id[i] for i in ids if i in by_id]

    # ---- routing ----------------------------------------------------------------------------------------------

    def starts(self, text: str) -> bool:
        return self._wants(text)

    def continues(self, shared: dict, text: str) -> bool:
        """A specific follow-up ("시험 형태는?", "과제 덜한 건?") about the candidates this conversation just showed."""
        if _resolve_other_department(text):
            return False
        if not (shared.get("selected") or shared.get("candidates")):
            return False
        return bool(_topic_of(text) or _COMPARE.search(text) and _GENERAL.search(text))

    def claims(self, shared: dict, text: str) -> bool:
        """Turns that must reach this flow even while another one is active: a review-based swap of a plan course,
        or a review question that names a course."""
        if _resolve_other_department(text) and not _SWAP.search(text):
            return False
        if _SWAP.search(text) and _LESS.search(text) and shared.get("plan") and (_topic_of(text) or "분반" in text):
            return True
        return bool((_topic_of(text) or _GENERAL.search(text)) and self._named(text, self._pool()))

    def _wants(self, text: str) -> bool:
        if _resolve_other_department(text):
            return False  # "경영학과 수업 …": the cross-major flow owns it
        topic = _topic_of(text) or (_GENERAL.search(text) and "general")
        if not topic:
            return False
        try:
            return bool(self._named(text, self._pool()))
        except Exception:  # noqa: BLE001
            return False

    def handle(self, ctx: FlowContext, text: str) -> FlowReply | None:
        st = ctx.state
        pool = self._pool()
        if not pool:
            return None
        other = _resolve_other_department(text)
        if other and not st.get("choices"):
            return None
        shared = ctx.shared
        # a choice list is waiting: "1번", "노란 교수", "02분반"
        if st.get("choices"):
            picked = self._pick(text, self._by_ids(st["choices"], pool))
            if picked is not None:
                st.pop("choices")
                return self._after_pick(ctx, [picked], pool)
            if not (_topic_of(text) or _GENERAL.search(text)):
                return None
        if st.get("proposal") and _APPLY.search(text) and (_PICK.search(text) or "반영" in text or "그걸" in text):
            return self._apply(ctx, text, pool)
        topic = _topic_of(text)
        named = self._named(text, pool)
        compare = bool(_COMPARE.search(text))
        wants_swap = bool(_SWAP.search(text) and _LESS.search(text) and (topic or "분반" in text))
        generic = bool(_GENERAL.search(text))
        if not (
            named or ((topic or generic or compare or wants_swap) and (st.get("selected") or shared.get("candidates")))
        ):
            return None
        if not named and generic and not topic and not compare and not wants_swap and not st.get("selected"):
            return None  # "강의평 좀 …" with only the cross-major candidates: that flow answers it
        if not topic and not generic and not compare and not wants_swap and not named:
            return None
        if topic:
            st["topic"] = topic
        topic = topic or st.get("topic") or "general"
        if wants_swap and shared.get("plan"):
            targets = self._plan_targets(ctx, named, pool)
            if not targets:
                return self._ask_which_plan(ctx, pool)
            st["selected"] = [c.course_id for c in targets]
            shared["selected"] = st["selected"]
            return self._propose(ctx, targets, topic, pool)
        # who is "that course"?
        if named:
            groups = self._group(named)
            if len(groups) > 1 and not (compare and len(groups) <= 3):
                return self._ask_which(ctx, named, topic)
            if not compare and len({c.professor for c in groups[0]}) > 1:
                return self._ask_which(ctx, groups[0], topic)  # several professors teach it: which one?
            targets = [g[0] for g in groups] if compare else [self._best(groups[0])]
        else:
            ids = (
                (shared.get("candidates") if compare else None) or st.get("selected") or shared.get("candidates") or []
            )
            cand = self._by_ids(ids, pool)
            if not cand:
                return None
            plural = re.search(r"수업들|과목들|모두|전부|다\s*(보여|알려)|들\s*강의평", text)
            if len(cand) > 1 and not compare and not plural:
                return self._ask_which(ctx, cand, topic)  # more than one possible course: never guess
            targets = cand if (compare or plural) else cand[:1]
        st["selected"] = [c.course_id for c in targets]
        shared["selected"] = st["selected"]
        if wants_swap:
            return self._propose(ctx, targets, topic, pool)
        if compare and len(targets) >= 2:
            return self._compare(ctx, targets, topic, pool)
        return self._answer(ctx, targets, topic, pool)

    # ---- helpers ----------------------------------------------------------------------------------------------

    @staticmethod
    def _group(sections: list) -> list[list]:
        """Sections grouped by course code, then by professor (one answer per professor, any of their sections)."""
        by_code: dict[str, list] = {}
        for c in sections:
            by_code.setdefault(c.code, []).append(c)
        return list(by_code.values())

    @staticmethod
    def _best(group: list):
        """One section for a course asked by name: the one with the most same-professor reviews."""
        pool = group
        return sorted(
            pool, key=lambda c: (-int((review_swap._own_stats(c) or {}).get("review_count") or 0), c.section)
        )[0]

    def _plan_targets(self, ctx: FlowContext, named: list, pool: list) -> list:
        """The course(s) of the open plan a swap request is about: named by code, or just shown / selected."""
        try:
            plan, _ = review_swap._load(ctx.user_id, int(ctx.shared["plan"]["id"]))
        except (ApiError, KeyError, ValueError):
            return []
        in_plan = {c.courseId: c for c in plan.courses}
        by_id = {c.course_id: c for c in pool}
        codes = {c.code for c in named}
        hits = [by_id[i] for i, pc in in_plan.items() if pc.courseCode in codes and i in by_id]
        if not hits:
            ids = ctx.state.get("selected") or ctx.shared.get("candidates") or []
            hits = [by_id[i] for i in ids if i in in_plan and i in by_id]
        return hits

    def _ask_which_plan(self, ctx: FlowContext, pool: list) -> FlowReply:
        plan, _ = review_swap._load(ctx.user_id, int(ctx.shared["plan"]["id"]))
        by_id = {c.course_id: c for c in pool}
        options = [by_id[c.courseId] for c in plan.courses if c.courseId in by_id][:_MAX_CHOICES]
        ctx.state["choices"] = [c.course_id for c in options]
        ctx.state["topic"] = "assignment"
        lines = ["시간표의 어느 과목을 바꿀까요? 번호나 과목명으로 알려 주세요."]
        lines += [
            f"{i}. {c.name} ({c.code}-{c.section}) · {c.professor or '교수 미상'}" for i, c in enumerate(options, 1)
        ]
        return FlowReply("\n".join(lines), "ask", self._sources(), None, {"llm": "none", "intent": "review_qa:choose"})

    def _pick(self, text: str, choices: list):
        m = _PICK.search(text)
        if m:
            n = int(m.group(1) or m.group(2) or {"첫": 1, "두": 2, "세": 3}.get(m.group(3), 0))
            if 1 <= n <= len(choices):
                return choices[n - 1]
        compact = _compact(text)
        hit = [
            c for c in choices if (c.professor and c.professor in text) or _compact(f"{c.code}-{c.section}") in compact
        ]
        return hit[0] if len(hit) == 1 else None

    def _ask_which(self, ctx: FlowContext, sections: list, topic: str) -> FlowReply:
        seen, options = set(), []
        for c in sections:
            key = (c.code, c.professor)
            if key in seen:
                continue
            seen.add(key)
            options.append(c)
        options = options[:_MAX_CHOICES]
        ctx.state["choices"] = [c.course_id for c in options]
        ctx.state["topic"] = topic
        when = X.section_times([c.course_id for c in options])
        lines = ["어느 과목·분반의 강의평을 볼까요? 번호나 교수 이름으로 알려 주세요."]
        for i, c in enumerate(options, 1):
            lines.append(
                f"{i}. {c.name} ({c.code}-{c.section}) · {c.professor or '교수 미상'} · {when.get(c.course_id, '시간 미정')}"
            )
        return FlowReply("\n".join(lines), "ask", self._sources(), None, {"llm": "none", "intent": "review_qa:choose"})

    def _after_pick(self, ctx: FlowContext, targets: list, pool: list) -> FlowReply:
        ctx.state["selected"] = [c.course_id for c in targets]
        ctx.shared["selected"] = ctx.state["selected"]
        return self._answer(ctx, targets, ctx.state.get("topic") or "general", pool)

    @staticmethod
    def _sources(reviews: bool = True) -> list[tuple[str, str]]:
        from app.features.timetable import catalog_source

        out = [("강의 카탈로그 2026-2 (실제)", catalog_source.real_source())]
        if reviews:
            out.append(("강의평 통계 (원문 미사용)", "data:review-stats"))
        return out

    # ---- answers ----------------------------------------------------------------------------------------------

    def _answer(self, ctx: FlowContext, targets: list, topic: str, pool: list) -> FlowReply:
        plan_id, in_plan = _open_plan(ctx)
        blocks = [
            self._one(c, review_topics.detail(c, pool), topic)
            + (f"\n[강의평 보기](/timetable?plans={plan_id}&course={c.course_id})" if c.course_id in in_plan else "")
            for c in targets
        ]
        calls = {
            "llm": "none", "intent": f"review_qa:{topic}", "candidates": len(targets),
            "tools": ["catalog.sections", "reviews.stats"],
        }  # fmt: skip
        return FlowReply("\n\n".join(blocks), "answered", self._sources(), None, calls)

    def _one(self, c, d: dict, topic: str) -> str:
        head = f"**{c.name}** ({c.code}-{c.section}) · {c.professor or '교수 미상'}"
        if d["scope"] == "none":
            return f"{head}\n**결론** 이 분반은 후기 미확보예요. 낮은 평가라는 뜻이 아니에요.\n**확인 범위** {d['syllabusNote']}"
        if d["scope"] == "other_professor":
            names = ", ".join(f"{o['professor']} {o['reviewCount']}건" for o in d["otherProfessors"])
            return (
                f"{head}\n**결론** 이 분반 교수의 후기는 확보되지 않았어요.\n"
                f"**확인 범위** 같은 과목 다른 교수 후기({names})는 과목 참고용이라 이 분반의 "
                f"{'시험·과제 등' if topic == 'general' else review_topics.TOPICS.get(topic, ('이 항목',))[0]} 판단에는 쓰지 않았어요. "
                f"{d['syllabusNote']}"
            )
        n = d["reviewCount"]
        topics = {t["key"]: t for t in d["topics"]}
        keys = list(topics) if topic == "general" else [topic]
        concl, basis = [], []
        for k in keys:
            t = topics[k]
            concl.append(self._conclusion(t, n))
            basis.append(self._basis(t, n))
        by_sem = self._semester_line(topics[keys[0]]) if len(keys) == 1 else ""
        scope_line = f"동일 과목·교수 후기 {n}건({d['semesters']}) — 수강생 후기이고 공식 정보가 아니에요."
        extra = [c for c in d["caveats"] if topic in ("exam", "general") or not c.startswith("시험 형식 언급")]
        if topic == "exam":
            extra.append("이번 학기 시험 형식은 확인되지 않았어요.")
        elif topic != "general":
            extra.append(f"이번 학기 {topics[topic]['label']} 운영은 확인되지 않았어요.")
        extra.append(d["syllabusNote"])
        return (
            f"{head}\n**결론** " + " ".join(concl) + f"\n**후기 근거** {scope_line} " + " ".join(basis)
            + (f" {by_sem}" if by_sem else "") + "\n**확인 범위** " + " ".join(extra)
        )  # fmt: skip

    @staticmethod
    def _conclusion(t: dict, n: int) -> str:
        label, m = t["label"], t["mentioned"]
        if t["status"] == "not_mentioned":
            return f"후기 {n}건 중 {_eul(label)} 언급한 후기는 없어요. {label}이 없다는 뜻은 아니에요."
        facts = sorted(t["facts"], key=lambda f: -f["count"])
        if t["key"] == "exam" and any(f["key"].startswith("exam_") for f in facts):
            f = next(f for f in facts if f["key"].startswith("exam_"))
            return f"동일 교수의 과거 후기 중 {f['count']}건이 {f['label']} 시험을 언급했어요."
        if t["key"] == "assignment" and facts:
            many = next((f["count"] for f in facts if f["key"] == "assignment_many"), 0)
            few = next((f["count"] for f in facts if f["key"] == "assignment_few"), 0)
            return f"과제를 언급한 후기 {m}건 중 '많다·부담' 표현 {many}건, '적다·없다' 표현 {few}건이에요."
        return f"후기 {n}건 중 {m}건이 {_eul(label)} 언급했어요."

    @staticmethod
    def _basis(t: dict, n: int) -> str:
        facts = ", ".join(f"{f['label']} {f['count']}건" for f in t["facts"])
        return f"{t['label']} 언급 {t['mentioned']}/{n}건" + (f" ({facts})" if facts else "") + "."

    @staticmethod
    def _semester_line(t: dict) -> str:
        rows = [f"{s['semester']} {s['mentioned']}/{s['reviews']}건" for s in t["bySemester"][-6:]]
        return ("학기별 언급: " + ", ".join(rows) + ".") if rows else ""

    # ---- compare ----------------------------------------------------------------------------------------------

    def _compare(self, ctx: FlowContext, targets: list, topic: str, pool: list) -> FlowReply:
        topic = topic if topic in review_topics.TOPICS else "assignment"
        label = review_topics.TOPICS[topic][0]
        scores = {}
        lines = [f"**{label} 비교** — 두 과목의 근거와 표본을 나란히 놓았어요."]
        for c in targets:
            d = review_topics.detail(c, pool)
            name = f"{c.name}({c.code}-{c.section}, {c.professor or '교수 미상'})"
            if d["scope"] != "same_professor":
                lines.append(
                    f"- {name}: 비교할 후기가 없어요({'다른 교수 후기만 있음' if d['scope'] == 'other_professor' else '후기 미확보'})."
                )
                continue
            t = next(t for t in d["topics"] if t["key"] == topic)
            n = d["reviewCount"]
            many = next((f["count"] for f in t["facts"] if f["key"] == "assignment_many"), 0)
            metric = many if topic == "assignment" else t["mentioned"]
            lines.append(
                f"- {name}: 후기 {n}건 중 {label} 언급 {t['mentioned']}건"
                + (f", '많다·부담' 표현 {many}건" if topic == "assignment" else "")
                + ("" if n >= review_topics.LOW_SAMPLE else " · 표본 5건 미만")
            )
            if n >= review_topics.LOW_SAMPLE and topic in ("assignment", "team_project"):
                scores[c.course_id] = (metric / n, c)
        if topic in ("assignment", "team_project") and len(scores) == len(targets) >= 2:
            ordered = sorted(scores.values(), key=lambda x: x[0])
            if ordered[0][0] < ordered[-1][0]:
                a = ordered[0][1]
                lines.append(
                    f"**결론** 후기 기준으로는 {a.name}({a.professor})가 {label} 부담 표현 비율이 더 낮아요"
                    f"({ordered[0][0]:.0%} vs {ordered[-1][0]:.0%}). 이번 학기 실제 부담은 확인되지 않았어요."
                )
            else:
                lines.append("**결론** 두 과목의 표현 비율이 같아서 후기만으로는 어느 쪽이 덜한지 말하기 어려워요.")
        else:
            lines.append(
                "**결론** 한쪽 이상은 비교할 근거(같은 교수 후기 5건 이상)가 부족해서 어느 쪽이 덜한지 판단하지 않아요."
            )
        lines.append("후기 미확보나 언급 없음은 부담이 적다는 뜻이 아니에요. " + review_topics.SYLLABUS_NOTE)
        return FlowReply(
            "\n".join(lines), "answered", self._sources(), None, {"llm": "none", "intent": "review_qa:compare"}
        )

    # ---- swap -------------------------------------------------------------------------------------------------

    def _plan_ref(self, ctx: FlowContext):
        return ctx.shared.get("plan")

    def _propose(self, ctx: FlowContext, targets: list, topic: str, pool: list) -> FlowReply:
        calls = {"llm": "none", "intent": "review_qa:swap_propose", "tools": ["reviews.stats", "timetable.verifier"]}
        ref = self._plan_ref(ctx)
        if not ref:
            return FlowReply(
                "바꿀 시간표가 이 대화에 없어요. 먼저 시간표를 만들거나 열어 주세요.",
                "ask",
                self._sources(),
                None,
                calls,
            )
        if len(targets) != 1:
            return self._ask_which(ctx, targets, topic)
        cur = targets[0]
        try:
            plan, _sem = review_swap._load(ctx.user_id, int(ref["id"]))
        except ApiError:
            return FlowReply("그 시간표를 찾지 못했어요. 다시 만들어 주세요.", "held", self._sources(), None, calls)
        if cur.course_id not in {c.courseId for c in plan.courses}:
            return FlowReply(
                f"{cur.name}({cur.code}-{cur.section})은 지금 시간표에 없어요. 시간표에 있는 과목을 골라 주세요.",
                "ask", self._sources(), None, calls,
            )  # fmt: skip
        full = X.with_sections_of(self._home_pool(ctx), [c.courseId for c in plan.courses])
        here = next((c for c in full if c.course_id == cur.course_id), cur)
        metric = "assignment" if topic in ("assignment", "general") else topic
        now = review_topics.detail(here, full)
        now_t = (
            next((t for t in now["topics"] if t["key"] == metric), None) if now["scope"] == "same_professor" else None
        )
        if now_t is None or now["reviewCount"] < review_topics.LOW_SAMPLE:
            return FlowReply(
                f"현재 {cur.name}({cur.code}-{cur.section})은 같은 교수 후기가 5건 미만이거나 없어서 "
                f"{review_topics.TOPICS[metric][0]}이 더 적은 분반과 비교할 수 없어요. 바꾸지 않았어요.",
                "answered", self._sources(), None, calls,
            )  # fmt: skip

        def score(det: dict, t: dict) -> float:
            many = next((f["count"] for f in t["facts"] if f["key"] == "assignment_many"), 0)
            return (many if metric == "assignment" else t["mentioned"]) / max(det["reviewCount"], 1)

        base = [
            c
            for c in X.base_courses(plan, {c.course_id: c for c in full}, lambda _i: None)
            if c.course_id != cur.course_id
        ]
        opts = []
        for cand in full:
            if cand.code != cur.code or cand.course_id == cur.course_id or not X.fits(base, cand):
                continue
            det = review_topics.detail(cand, full)
            if det["scope"] != "same_professor" or det["reviewCount"] < review_topics.LOW_SAMPLE:
                continue
            t = next(t for t in det["topics"] if t["key"] == metric)
            if score(det, t) < score(now, now_t):
                opts.append((score(det, t), cand, det, t))
        label = review_topics.TOPICS[metric][0]
        if not opts:
            return FlowReply(
                f"{cur.name}의 다른 분반 중 {label} 언급이 더 적고 시간이 겹치지 않는 분반을 찾지 못했어요. "
                "같은 교수 후기 5건 미만인 분반은 비교에서 뺐어요.",
                "answered", self._sources(), None, calls,
            )  # fmt: skip
        opts.sort(key=lambda o: (o[0], -o[2]["reviewCount"]))
        opts = opts[:3]
        ctx.state["proposal"] = {"planId": int(ref["id"]), "replace": cur.course_id, "options": [o[1].course_id for o in opts],
                                 "topic": metric}  # fmt: skip
        lines = [f"{cur.name}의 분반을 후기에서 {label} 부담 표현이 더 적은 쪽으로 바꾸는 안이에요. 고르면 반영할게요."]
        lines.append(
            f"- 지금: {cur.section}분반 · {cur.professor} · {X.section_times([cur.course_id]).get(cur.course_id, '시간 미정')} · {cur.credits:g}학점 · {label} 언급 {now_t['mentioned']}/{now['reviewCount']}건{self._many(now_t)}"
        )
        for i, (_s, cand, det, t) in enumerate(opts, 1):
            lines.append(
                f"{i}. {cand.section}분반 · {cand.professor} · {X.section_times([cand.course_id]).get(cand.course_id, '시간 미정')} · {cand.credits:g}학점 "
                f"(학점 {cand.credits - cur.credits:+g}) · {label} 언급 {t['mentioned']}/{det['reviewCount']}건{self._many(t)} "
                f"({det['semesters']}) · 시간 충돌 없음"
            )
        lines.append('원하는 번호로 "1번으로 바꿔줘"라고 해 주세요. 이번 학기 실제 부담은 확인되지 않았어요.')
        return FlowReply("\n".join(lines), "answered", self._sources(), None, calls)

    @staticmethod
    def _many(t: dict) -> str:
        many = next((f["count"] for f in t["facts"] if f["key"] == "assignment_many"), 0)
        return f"(그중 '많다·부담' {many}건)" if t["key"] == "assignment" else ""

    def _home_pool(self, ctx: FlowContext) -> list:
        from app.features.chat.flows.cross_major import SEMESTER, _profile_department

        return self.service._pool(_profile_department(ctx.user_id), SEMESTER)[0]

    def _apply(self, ctx: FlowContext, text: str, pool: list) -> FlowReply | None:
        prop = ctx.state.get("proposal")
        m = _PICK.search(text)
        idx = int(m.group(1) or m.group(2) or {"첫": 1, "두": 2, "세": 3}.get(m.group(3), 0)) if m else 1
        if not prop or not (1 <= idx <= len(prop["options"])):
            return None
        calls = {"llm": "none", "intent": "review_qa:swap_apply", "tools": ["timetable.verifier"]}
        plan, _ = review_swap._load(ctx.user_id, prop["planId"])
        full = X.with_sections_of(self._home_pool(ctx), [c.courseId for c in plan.courses])
        try:
            res = review_swap.swap(ctx.user_id, prop["planId"], prop["replace"], prop["options"][idx - 1], full)
        except ApiError as exc:
            return FlowReply(f"바꾸지 못했어요({exc.message}).", "held", self._sources(), None, calls)
        ctx.state.pop("proposal", None)
        out = res["plan"]
        ctx.shared["plan"] = {"id": out["timetableId"]}
        a, b = res["change"]["from"], res["change"]["to"]
        text_out = (
            f"반영했어요. {a['courseName']} {a['section']}분반({a['professor']}) → {b['section']}분반({b['professor']}).\n"
            f"- 시간: {a['times']} → {b['times']} · 총 {out['totalCredits']:g}학점 · 시간 충돌 없음(코드 검증)\n"
            f"[바뀐 시간표 보기](/timetable?plans={out['timetableId']})"
        )
        return FlowReply(text_out, "answered", self._sources(), None, calls)


def _resolve_other_department(text: str) -> bool:
    """The turn names another department with a course word: the cross-major flow owns it."""
    try:
        from .cross_major import _COURSE, _resolve

        return bool(_COURSE.search(text) and _resolve(text).found)
    except Exception:  # noqa: BLE001
        return False
