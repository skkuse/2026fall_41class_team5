"""FakeChatService: scripted SSE scenarios so the UI can exercise every state.

Trigger words in the question:
  (default)        -> answered with sources (+ deadline when it contains "장학")
  "범위밖"/"날씨"    -> out_of_scope
  "보류"           -> held with department
  "리셋"           -> reset event, then answered
  "오류"           -> ErrorEvent LLM_UNAVAILABLE after the first event
  "503"            -> ApiError before the first event (stream never starts)
  "느림"           -> never finishes (exercises the 30 s TIMEOUT in the router)
Delays imitate the real cadence so loading states are visible.
"""

import asyncio

from app.contracts import chat as C
from app.errors import ApiError

from . import state

SKKU = C.Source(title="국가장학금 신청 안내", url="https://demo.skku.edu/notice/5501", postedAt="2026-11-20")
SUGAR = C.Source(title="한국장학재단 안내", url="https://www.kosaf.go.kr/guide", postedAt=None)


class FakeChatService:
    async def ask(self, user_id, session_id, question):
        if "503" in question:
            raise ApiError(
                503, "LLM_UNAVAILABLE", "지금은 질문에 답할 수 없어요. 잠시 후 다시 시도해 주세요.", retryable=True
            )
        s = state.get(user_id)
        chat_id = state.next_chat_id()

        yield C.StatusEvent(stage="searching", detail="학교 자료를 찾고 있어요")
        await asyncio.sleep(0.15)

        if "느림" in question:
            await asyncio.sleep(3600)
        if "범위밖" in question or "날씨" in question:
            yield C.DeltaEvent(text="캠퍼스 생활과 관련된 질문에 답할 수 있어요. 학사·장학·활동·시간표를 물어보세요.")
            s.chats[chat_id] = {"question": question, "sources": [], "deadline": None}
            yield C.DoneEvent(chatId=chat_id, status="out_of_scope")
            return
        if "보류" in question:
            yield C.StatusEvent(stage="verifying", detail="공식 출처를 확인하고 있어요")
            await asyncio.sleep(0.15)
            yield C.DeltaEvent(text="공식 출처에서 확인된 내용이 없어 답변을 보류해요. 담당 부서에 문의해 주세요.")
            s.chats[chat_id] = {"question": question, "sources": [], "deadline": None}
            yield C.DoneEvent(
                chatId=chat_id,
                status="held",
                department=C.Department(
                    name="학생지원팀", contact="연락처 미확인 · 학교 홈페이지에서 담당 부서를 확인하세요"
                ),
            )
            return
        if "리셋" in question:
            yield C.DeltaEvent(text="잘못된 문장이 섞인 초안입니다 [9].")
            await asyncio.sleep(0.1)
            yield C.StatusEvent(stage="retrying", detail="검증에 실패해 다시 작성하고 있어요")
            yield C.ResetEvent()
        if "오류" in question:
            yield C.ErrorEvent(
                code="LLM_UNAVAILABLE", message="답변을 만들지 못했어요. 다시 시도해 주세요.", retryable=True
            )
            return

        yield C.StatusEvent(stage="verifying", detail="공식 출처를 확인하고 있어요")
        await asyncio.sleep(0.15)
        scholarship = "장학" in question
        sentences = (
            ["1차 신청은 12월 말까지예요 [1].", " 한국장학재단 홈페이지에서 신청하고 서류를 제출하세요 [2]."]
            if scholarship
            else ["수강신청은 GLS에서 학년별 일정에 맞춰 진행해요 [1]."]
        )
        for sentence in sentences:
            yield C.DeltaEvent(text=sentence)
            await asyncio.sleep(0.08)
        sources = [SKKU, SUGAR] if scholarship else [SKKU]
        deadline = state.day_offset(14) if scholarship else None
        s.chats[chat_id] = {"question": question, "sources": [x.model_dump() for x in sources], "deadline": deadline}
        yield C.DoneEvent(
            chatId=chat_id,
            status="answered",
            sources=sources,
            deadline=deadline,
            deadlineNoticeId=5501 if deadline else None,
        )

    def rate(self, user_id, chat_id, rating):
        if chat_id not in state.get(user_id).chats:
            raise ApiError(404, "NOT_FOUND", "대화를 찾을 수 없어요.")
        return C.RatingResponse(chatId=chat_id, rating=rating, reviewCaseCreated=rating == "down")
