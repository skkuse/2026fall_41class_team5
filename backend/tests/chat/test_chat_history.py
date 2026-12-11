"""Ask Campus history (beta): a conversation survives leaving the page, reloads and server restarts; each user sees
only their own; rename/delete; a dropped stream is restored as unfinished and a retry does not duplicate it."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import services
from app.contracts import chat as C
from app.errors import ApiError
from app.features.chat.service import Service
from app.features.chat.store import ChatLogStore
from app.main import create_app

A = {"X-Dev-User": "history-a"}
B = {"X-Dev-User": "history-b"}


async def _agent(user_id, session_id, question):
    yield C.StatusEvent(stage="searching")
    yield C.DeltaEvent(text=f"답변: {question}")
    yield C.DoneEvent(
        chatId=0,
        status="answered",
        sources=[C.Source(title="학사 공지", url="https://www.skku.edu/notice/1")],
        deadline="2026-12-18",
    )


async def _held(user_id, session_id, question):
    yield C.DeltaEvent(text="확인된 자료가 없어요.")
    yield C.DoneEvent(chatId=0, status="held", department=C.Department(name="학생지원팀", contact="학교 홈페이지 확인"))


def _ask(chat, user, session, question):
    async def go():
        return [e async for e in chat.ask(user, session, question)]

    return asyncio.run(go())


def test_turns_are_restored_after_a_restart(tmp_path):
    db = str(tmp_path / "app.db")
    _ask(Service(db_path=db, agent=_agent), "u", "s1", "수강신청 일정 알려줘")
    _ask(Service(db_path=db, agent=_held), "u", "s1", "학생증 재발급")
    again = Service(db_path=db, agent=_agent)  # a new process reads the same database
    [summary] = again.sessions("u")
    assert summary["sessionId"] == "s1" and summary["title"] == "수강신청 일정 알려줘" and summary["turns"] == 2
    turns = again.session("u", "s1")["turns"]
    assert [t["question"] for t in turns] == ["수강신청 일정 알려줘", "학생증 재발급"]
    assert turns[0]["answer"] == "답변: 수강신청 일정 알려줘" and turns[0]["status"] == "answered"
    assert turns[0]["sources"][0]["url"] == "https://www.skku.edu/notice/1" and turns[0]["deadline"] == "2026-12-18"
    assert turns[1]["status"] == "held" and turns[1]["department"]["name"] == "학생지원팀"


def test_users_never_see_each_others_conversations(tmp_path):
    chat = Service(db_path=str(tmp_path / "app.db"), agent=_agent)
    _ask(chat, "a", "shared-id", "내 질문")
    assert chat.sessions("b") == []
    for call in (
        lambda: chat.session("b", "shared-id"),
        lambda: chat.rename_session("b", "shared-id", "남의 대화"),
        lambda: chat.delete_session("b", "shared-id"),
    ):
        with pytest.raises(ApiError) as err:
            call()
        assert getattr(err.value, "status", None) == 404
    assert chat.session("a", "shared-id")["title"] == "내 질문"


def test_rename_and_delete(tmp_path):
    chat = Service(db_path=str(tmp_path / "app.db"), agent=_agent)
    _ask(chat, "u", "s1", "첫 질문")
    _ask(chat, "u", "s2", "둘째 대화")
    assert chat.rename_session("u", "s1", "  장학 정리  ")["title"] == "장학 정리"
    with pytest.raises(ApiError):
        chat.rename_session("u", "s1", "")
    chat.delete_session("u", "s2")
    assert [s["sessionId"] for s in chat.sessions("u")] == ["s1"]
    assert chat.sessions("u")[0]["title"] == "장학 정리"


def test_a_dropped_stream_is_unfinished_and_a_retry_replaces_it(tmp_path):
    chat = Service(db_path=str(tmp_path / "app.db"), agent=_agent)

    async def leave_early():
        stream = chat.ask("u", "s1", "졸업요건 알려줘")
        async for event in stream:
            if isinstance(event, C.DeltaEvent):
                break  # the browser left after the first fragment
        await stream.aclose()

    asyncio.run(leave_early())
    [turn] = chat.session("u", "s1")["turns"]
    assert turn["status"] == "interrupted" and turn["answer"] == "답변: 졸업요건 알려줘"
    _ask(chat, "u", "s1", "졸업요건 알려줘")  # retry
    turns = chat.session("u", "s1")["turns"]
    assert len(turns) == 1 and turns[0]["status"] == "answered"
    _ask(chat, "u", "s1", "졸업요건 알려줘")  # asking a finished question again is a new turn
    assert len(chat.session("u", "s1")["turns"]) == 2


def test_older_databases_are_upgraded_in_place(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE chat_logs (chat_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, session_id TEXT "
        "NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', status TEXT, sources TEXT NOT NULL "
        "DEFAULT '[]', deadline TEXT, rating TEXT, created_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO chat_logs (user_id, session_id, question, answer, status, created_at) "
        "VALUES ('u','old','예전 질문','예전 답','answered','2026-12-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    store = ChatLogStore(str(db))
    assert store.sessions("u")[0]["title"] == "예전 질문"
    assert store.session("u", "old")["turns"][0]["answer"] == "예전 답"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CP_BETA", "1")
    monkeypatch.setenv("CP_DB", str(tmp_path / "api.db"))
    services.reset_cache()
    monkeypatch.setattr(services, "get", lambda name, _chat=Service(agent=_agent): _chat)
    yield TestClient(create_app())
    services.reset_cache()


def test_history_api_round_trip(client):
    with client.stream(
        "POST", "/api/v1/chat/messages", json={"sessionId": "api-1", "question": "장학금 알려줘"}, headers=A
    ) as r:
        assert r.status_code == 200 and "event: done" in r.read().decode()
    listed = client.get("/api/v1/chat/sessions", headers=A).json()["sessions"]
    assert [s["sessionId"] for s in listed] == ["api-1"]
    assert client.get("/api/v1/chat/sessions", headers=B).json()["sessions"] == []
    assert client.get("/api/v1/chat/sessions/api-1", headers=B).status_code == 404
    assert client.get("/api/v1/chat/sessions/api-1", headers=A).json()["turns"][0]["question"] == "장학금 알려줘"
    assert client.patch("/api/v1/chat/sessions/api-1", json={"title": "장학"}, headers=B).status_code == 404
    assert client.patch("/api/v1/chat/sessions/api-1", json={"title": "장학"}, headers=A).json()["title"] == "장학"
    assert client.delete("/api/v1/chat/sessions/api-1", headers=B).status_code == 404
    assert client.delete("/api/v1/chat/sessions/api-1", headers=A).status_code == 204
    assert client.get("/api/v1/chat/sessions", headers=A).json()["sessions"] == []
