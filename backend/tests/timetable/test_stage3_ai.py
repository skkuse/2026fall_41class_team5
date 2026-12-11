"""Stage 3 (FR-F5-02/03, Agent Core): LLM condition reading verified by code, embedding search with a file cache,
and the CourseAgent on P1's ToolRegistry/Trace/Verifier. A fake client stands in for the TA-key LLM; the real
client is never reachable from tests (llm.client() returns None under pytest)."""

import json

import pytest
from fastapi.testclient import TestClient

from app import services
from app.agent.core.trace import TraceBuffer
from app.contracts.timetable import ParsedConditions
from app.fakes import state
from app.features.memory import db
from app.features.timetable import llm, semantic
from app.features.timetable.agent import TOOLS, CourseAgent
from app.features.timetable.llm_conditions import LLM_NOTE, interpret, verify
from app.features.timetable.seed import SEED_COURSES
from app.main import create_app

_DIMS = (("인공지능", "머신러닝", "ai"), ("데이터", "자료"), ("소프트웨어",), ("영어",), ("글쓰기",))


class FakeLLM:
    name = "fake-chat"
    embed_name = "fake-embed"

    def __init__(self, reply: dict | None = None):
        self.reply = reply
        self.embedded: list[str] = []
        self.chats = 0

    def chat_json(self, system: str, user: str) -> dict | None:
        self.chats += 1
        return self.reply

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return [[1.0 if any(w in t.lower() for w in words) else 0.0 for words in _DIMS] + [0.05] for t in texts]


@pytest.fixture(autouse=True)
def private(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_PRIVATE_DATA", str(tmp_path / "private"))


@pytest.fixture()
def real(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MODE", "real")
    monkeypatch.setenv("CP_DB", str(tmp_path / "ai.sqlite"))
    services.reset_cache()
    db.reset()
    state.reset()
    with TestClient(create_app()) as c:
        yield c
    services.reset_cache()
    db.reset()


def gen(client, user, request="", **conditions):
    body = {"semester": "2027-1", "request": request, "residence": "commute", "conditions": conditions}
    return client.post("/api/v1/timetables/generate", headers={"X-Dev-User": user}, json=body)


# --- LLM client config -------------------------------------------------------------------------------
def test_no_key_means_offline_and_tests_never_reach_the_network(monkeypatch):
    monkeypatch.setenv("CP_ALLOW_PAID_LLM", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder-not-a-key")
    assert llm.Config.load() is not None  # configured ...
    assert llm.client() is None and not llm.available()  # ... but pytest stays offline


def test_config_needs_both_flag_and_key(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "_ENV_FILE", tmp_path / ".env")
    llm._dotenv.cache_clear()
    monkeypatch.delenv("CP_ALLOW_PAID_LLM", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert llm.Config.load() is None
    (tmp_path / ".env").write_text("# comment\nCP_ALLOW_PAID_LLM=1\nOPENAI_API_KEY='abc'\nOTHER=x\n", encoding="utf-8")
    llm._dotenv.cache_clear()
    config = llm.Config.load()
    assert config is not None and config.api_key == "abc" and config.model == "gpt-4o-mini"
    assert "OTHER" not in llm._dotenv()
    llm._dotenv.cache_clear()


def test_client_errors_fall_back_to_none():
    class Broken(FakeLLM):
        def chat_json(self, system, user):
            raise RuntimeError("boom")

    with llm.use_client(Broken()):
        assert llm.chat_json("s", "u") is None


# --- condition reading -------------------------------------------------------------------------------
def test_verify_drops_values_not_grounded_in_the_request():
    raw = {
        "interests": ["ai", "astrology"],
        "freeDays": ["FRI", "THU"],
        "minCredits": 21,
        "maxCredits": 15,
        "keepLunch": True,
        "avoidSlots": [
            {"day": "MON", "startPeriod": 1, "endPeriod": 2},
            {"day": "TUE", "startPeriod": 1, "endPeriod": 99},
        ],
        "unapplied": ["교수님 선호"],
    }
    conditions, query, dropped = verify(raw, "금요일 공강, 15학점까지, 인공지능 듣고 싶어")
    assert conditions.interests == ["ai"]
    assert conditions.freeDays == []  # 목 is not in the text: the reading is wrong, so none of its days are kept
    assert conditions.minCredits is None and conditions.maxCredits == 15  # 21 is not in the text
    assert conditions.keepLunch is False  # lunch was never mentioned
    assert [(s.day, s.startPeriod, s.endPeriod) for s in conditions.avoidSlots] == [("MON", 1, 2)]
    assert conditions.notes == ["교수님 선호"] and query == ""
    assert {"freeDays", "credits", "avoidSlots"} <= set(dropped)


def test_interpret_uses_llm_then_rules_and_selected_values_win():
    text = "금요일은 쉬고 싶고 월요일 오전은 피하고 싶어. 머신러닝 쪽 관심 있어"
    reply = {
        "interests": [],
        "interestQuery": "머신러닝",
        "freeDays": ["FRI"],
        "avoidSlots": [{"day": "MON", "startPeriod": 1, "endPeriod": 2}],
    }
    with llm.use_client(FakeLLM(reply)):
        reading = interpret(text)
        assert reading.used_llm and reading.interest_query == "머신러닝"
        assert reading.conditions.freeDays == ["FRI"] and reading.conditions.avoidSlots[0].day == "MON"
        assert LLM_NOTE in reading.conditions.notes
        chosen = interpret(text, ParsedConditions(freeDays=["WED"], minCredits=12))
        assert chosen.conditions.freeDays == ["WED"] and chosen.conditions.minCredits == 12
    with llm.use_client(FakeLLM(None)):  # LLM failed -> deterministic rules, no LLM note
        fallback = interpret(text)
        # the rules count a day only next to a free-day word, so "월요일 오전은 피하고" is not a free Monday
        assert not fallback.used_llm and fallback.conditions.freeDays == ["FRI"]
        assert LLM_NOTE not in fallback.conditions.notes
    assert not interpret(text).used_llm  # no client at all


@pytest.mark.parametrize(
    "text, days",
    [
        ("월수 공강", ["MON", "WED"]),
        ("화목 쉬고 싶어", ["TUE", "THU"]),
        ("월,금 공강으로", ["MON", "FRI"]),
        ("월화수목금 다 공강", ["MON", "TUE", "WED", "THU", "FRI"]),
        ("금공강", ["FRI"]),
        ("공강은 금요일로", ["FRI"]),
        ("수요일엔 수업 빼줘", ["WED"]),
        ("AI 수업 듣고 싶어", []),  # 수 of 수업 is not a day
        ("월요일 수업은 많아도 돼", []),
    ],
)
def test_short_day_runs_are_read_by_code(text, days):
    from app.features.timetable.conditions import free_days_in

    assert free_days_in(text) == days


def test_llm_reading_free_days_backwards_is_replaced_by_code():
    # seen with the class key: "월수 공강" came back as TUE/THU/FRI ("수업이 월수에만")
    with llm.use_client(FakeLLM({"freeDays": ["TUE", "THU", "FRI"]})):
        assert interpret("월수 공강").conditions.freeDays == ["MON", "WED"]
    with llm.use_client(FakeLLM({"freeDays": ["MON", "FRI"]})):
        assert interpret("화목 쉬고 싶어").conditions.freeDays == ["TUE", "THU"]
    with llm.use_client(FakeLLM({"freeDays": ["WED"]})):  # code finds none: the grounded LLM reading stays
        assert interpret("수요일 하루는 비었으면 해").conditions.freeDays == ["WED"]


# --- embedding search --------------------------------------------------------------------------------
def test_semantic_match_finds_related_names_and_caches_vectors():
    fake = FakeLLM()
    with llm.use_client(fake):
        close = semantic.match(SEED_COURSES, "머신러닝")
        assert list(close) == ["SWE-AI"]
        first = len(fake.embedded)
        semantic.match(SEED_COURSES, "데이터 분석")
        assert len(fake.embedded) == first + 1  # only the new query; names come from the cache file
    cached = json.loads(semantic.cache_path().read_text(encoding="utf-8"))
    assert set(cached["fake-embed"]) == {c.name for c in SEED_COURSES}


def test_semantic_match_without_client_is_empty():
    assert semantic.match(SEED_COURSES, "머신러닝") == {}


def test_generate_uses_llm_reading_and_embedding_search(real, no_catalog):
    reply = {"interests": [], "interestQuery": "머신러닝", "freeDays": ["FRI"]}
    with llm.use_client(FakeLLM(reply)):
        res = gen(real, "ai-user", "금요일은 쉬고 머신러닝 관련 수업 듣고 싶어", minCredits=3, maxCredits=9)
    body = res.json()
    assert res.status_code == 200 and body["status"] == "ok"
    notes = body["parsedConditions"]["notes"]
    assert any("(conditions: llm)" in n for n in notes) and any("(search: embedding)" in n for n in notes)
    assert body["parsedConditions"]["freeDays"] == ["FRI"]
    courses = [c for plan in body["plans"] for c in plan["courses"]]
    assert all(s["day"] != "FRI" for c in courses for s in c["schedule"])
    ai = [c for c in courses if c["courseId"] == "SWE-AI"]
    assert ai and ai[0]["reason"] == "관심 분야와 의미가 비슷해요"
    assert "semantic" not in body["parsedConditions"]["interests"]  # internal tag never leaks to the contract


def test_generate_offline_keeps_keyword_topics(real, no_catalog):
    body = gen(real, "kw-user", "인공지능 듣고 싶어", minCredits=3, maxCredits=9).json()
    notes = body["parsedConditions"]["notes"]
    assert not any("(conditions: llm)" in n or "(search: embedding)" in n for n in notes)
    assert body["parsedConditions"]["interests"] == ["ai"]


# --- CourseAgent -------------------------------------------------------------------------------------
def test_course_agent_answers_with_cited_tool_results_and_trace(real, no_catalog):
    gen(real, "agent-user", minCredits=3, maxCredits=9)  # saves residence
    buffer = TraceBuffer(enabled=True)
    answer = CourseAgent(trace_buffer=buffer).handle("agent-user", "인공지능 과목 넣어서 9학점 이하로 짜줘")
    assert answer.verifier == "ok" and answer.lines
    assert all(line["citations"] for line in answer.lines)
    assert any("학점이에요" in str(line["text"]) for line in answer.lines)
    assert {"graduation_checker", "syllabus_search", "timetable_solver"} <= set(answer.tools) <= TOOLS
    assert answer.response is not None and answer.response.status == "ok"
    trace = buffer.snapshot()[-1]
    tools = [e for e in trace["events"] if e["name"] == "tool"]
    assert [e["tool"] for e in tools][:3] == ["graduation_checker", "syllabus_search", "timetable_solver"]
    assert all("question" not in e for e in tools)  # only argument names are traced, never values
    assert "인공지능" not in json.dumps(trace["question"], ensure_ascii=False)  # metadata only


def test_course_agent_reports_api_errors_as_plain_lines(real, no_catalog):
    answer = CourseAgent(trace_buffer=TraceBuffer(enabled=False)).handle("no-residence", "시간표 짜줘")
    assert answer.response is None
    assert any("통학" in str(line["text"]) for line in answer.lines)
