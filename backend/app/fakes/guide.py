"""FakeGuideService."""

from app.contracts import guide as G
from app.errors import ApiError

from . import state

CARDS = [
    (
        1,
        "수강신청",
        "수강신청과 수강정정",
        "ok",
        "수강신청은 GLS에서 학년별 일정에 맞춰 진행해요 [1]. 책가방에 미리 담아 두면 편해요 [2].",
        ["https://demo.skku.edu/notice/5504", "https://demo.skku.edu/guide/bookbag"],
        "수강신청 기간이 2월 22일로 바뀌었어요.",
    ),
    (
        2,
        "장학",
        "국가장학금 신청 방법",
        "ok",
        "한국장학재단에서 1차 신청 기간 안에 신청해야 해요 [1]. 서류 제출도 함께 확인하세요 [2].",
        ["https://demo.skku.edu/notice/5501", "https://www.kosaf.go.kr"],
        None,
    ),
    (
        3,
        "생활",
        "캠퍼스 공간 안내",
        "needs_check",
        "도서관과 메이커스페이스 이용 방법을 안내해요 [1].",
        ["https://demo.skku.edu/notice/5505"],
        None,
    ),
]
ITEMS = [(7, "학생증 발급", 5), (8, "수강정정 확인", 2), (9, "국가장학금 신청", 3)]
UPDATED = "2026-12-01T09:00:00+09:00"


class FakeGuideService:
    def categories(self, user_id):
        return G.GuideCategories(categories=sorted({c[1] for c in CARDS}))

    def cards(self, user_id, category):
        return G.GuideCardList(
            cards=[
                G.GuideCardSummary(cardId=c[0], category=c[1], title=c[2], updatedAt=UPDATED, status=c[3])
                for c in CARDS
                if category in (None, "", c[1])
            ]
        )

    def card(self, user_id, card_id):
        for c in CARDS:
            if c[0] == card_id:
                return G.GuideCardDetail(
                    cardId=c[0],
                    category=c[1],
                    title=c[2],
                    status=c[3],
                    body=c[4],
                    sourceUrls=c[5],
                    updatedAt=UPDATED,
                    checkedAt=state.now_iso(),
                    changeSummary=c[6],
                )
        raise ApiError(404, "NOT_FOUND", "가이드 카드를 찾을 수 없어요.")

    def checklist(self, user_id):
        s = state.get(user_id)
        return G.Checklist(
            items=[
                G.ChecklistItem(itemId=i, title=t, deadline=state.day_offset(d), done=s.checklist.get(i, False))
                for i, t, d in ITEMS
            ]
        )

    def update_item(self, user_id, item_id, req):
        if item_id not in {i for i, _, _ in ITEMS}:
            raise ApiError(404, "NOT_FOUND", "체크리스트 항목을 찾을 수 없어요.")
        s = state.get(user_id)
        last = s.checklist_changed_at.get(item_id, "")
        applied = req.changedAt >= last  # stale offline changes are not applied (UC-04 E2)
        if applied:
            s.checklist[item_id], s.checklist_changed_at[item_id] = req.done, req.changedAt
        return G.ChecklistUpdateResponse(
            itemId=item_id,
            done=s.checklist.get(item_id, False),
            applied=applied,
            updatedAt=s.checklist_changed_at.get(item_id, state.now_iso()),
        )
