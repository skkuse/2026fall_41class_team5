"""FakeBriefingService: 5 demo cards with deadlines relative to today."""

from app.contracts import briefing as B
from app.contracts import chat as C
from app.errors import ApiError

from . import state

# (id, title, summary, offset|None, certain, reason, guideCardId)
_BASE = [
    (
        5501,
        "2027학년도 1학기 국가장학금 신청",
        "신청 기간과 제출 서류를 미리 확인하세요.",
        3,
        True,
        "마감 D-3 · 학부생 대상",
        2,
    ),
    (
        5502,
        "소프트웨어대학 학부 연구생 모집",
        "관심 연구실에서 첫 연구 경험을 시작해 보세요.",
        7,
        True,
        "소프트웨어학과 대상",
        None,
    ),
    (
        5503,
        "겨울방학 글로벌 버디 프로그램",
        "교환학생과 언어·문화를 나누는 프로그램이에요.",
        12,
        False,
        "관심 주제: 국제교류",
        None,
    ),
    (
        5504,
        "수강신청 안내 및 일정",
        "학년별 수강신청 일정과 책가방 사용법을 안내해요.",
        20,
        True,
        "같은 학과 신입생이 많이 확인함",
        1,
    ),
    (
        5505,
        "교내 메이커스페이스 이용 안내",
        "장비 예약과 안전 교육 방법을 소개해요.",
        None,
        False,
        "학교생활 가이드",
        3,
    ),
]


def _card(row, pinned: bool) -> B.BriefingCard:
    bid, title, summary, offset, certain, reason, guide = row
    return B.BriefingCard(
        briefingId=bid,
        title=title,
        summary=summary,
        sourceUrl=f"https://demo.skku.edu/notice/{bid}",
        reason=reason,
        isPinned=pinned,
        guideCardId=guide,
        deadline=state.day_offset(offset) if offset is not None else None,
        dday=offset if certain else None,  # contract: null if no/uncertain deadline
        deadlineCertain=certain,
    )


class FakeBriefingService:
    def _guard(self, user_id):
        if not state.get(user_id).onboarding_done:
            raise ApiError(409, "ONBOARDING_REQUIRED", "온보딩을 먼저 완료해 주세요.")

    def today(self, user_id):
        self._guard(user_id)
        s = state.get(user_id)
        cards = [_card(r, r[0] in s.pinned) for r in _BASE]
        cards += [
            B.BriefingCard.model_validate(c | {"isPinned": c["briefingId"] in s.pinned}) for c in s.extra_briefings
        ]
        cards.sort(key=lambda c: (not c.isPinned, c.dday if c.dday is not None else 10_000))
        return B.BriefingToday(briefDate=state.today().isoformat(), isStale=False, briefings=cards[:10])

    def view(self, user_id, briefing_id):
        self._guard(user_id)
        state.get(user_id).viewed.add(briefing_id)

    def pin(self, user_id, briefing_id, pinned):
        self._guard(user_id)
        s = state.get(user_id)
        known = {r[0]: r for r in _BASE} | {c["briefingId"]: c for c in s.extra_briefings}
        if briefing_id not in known:
            raise ApiError(404, "NOT_FOUND", "카드를 찾을 수 없어요.")
        (s.pinned.add if pinned else s.pinned.discard)(briefing_id)
        row = known[briefing_id]
        # Same rule as the real service: alerts only for a confirmed deadline.
        if isinstance(row, tuple):
            has_deadline = row[3] is not None and bool(row[4])
        else:
            has_deadline = row.get("deadline") is not None and bool(row.get("deadlineCertain", True))
        offsets = s.profile.get("notifyOffsets", []) if (pinned and has_deadline) else []
        return B.PinResponse(briefingId=briefing_id, isPinned=pinned, alertOffsets=offsets)

    def pin_from_chat(self, user_id, chat_id):
        self._guard(user_id)
        s = state.get(user_id)
        chat = s.chats.get(chat_id)
        if not chat or not chat.get("deadline"):
            raise ApiError(404, "NOT_FOUND", "고정할 마감 정보가 없어요.")
        bid = state.next_briefing_id()
        s.extra_briefings.append(
            {
                "briefingId": bid,
                "title": chat["question"][:40],
                "summary": "Ask Campus 답변에서 고정한 마감 정보예요.",
                "sourceUrl": chat["sources"][0]["url"] if chat["sources"] else None,
                "reason": "내가 고정한 답변",
                "guideCardId": None,
                "deadline": chat["deadline"],
                "dday": 14,
                "deadlineCertain": True,
            }
        )
        s.pinned.add(bid)
        return C.ChatPinResponse(briefingId=bid, isPinned=True)
