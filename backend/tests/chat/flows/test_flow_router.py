"""Router policy: starts > active follow-up > agent; greetings go to the agent; new chats start empty."""

from app.features.chat.flows.base import FlowReply
from app.features.chat.flows.router import FlowRouter


class Echo:
    def __init__(self, name, word):
        self.name, self.word, self.seen = name, word, []

    def starts(self, text):
        return self.word in text

    def handle(self, ctx, text):
        if not (self.starts(text) or (ctx.active and "그중" in text)):
            return None
        ctx.state["n"] = ctx.state.get("n", 0) + 1
        self.seen.append((ctx.active, ctx.state["n"]))
        return FlowReply(f"{self.name}:{ctx.state['n']}", "answered")


def test_start_followup_greeting_new_topic_and_new_chat():
    a, b = Echo("a", "장학"), Echo("b", "동아리")
    r = FlowRouter([a, b])
    assert r.handle("u", "s", "장학금 있어?")[1].text == "a:1"
    assert r.handle("u", "s", "안녕") is None and r.active("u", "s") == "a"
    assert r.handle("u", "s", "그중 제일 빠른 건?")[1].text == "a:2"
    assert r.handle("u", "s", "동아리 추천해줘")[0] == "b"
    assert r.handle("u", "s", "그중 인사캠만")[1].text == "b:2"
    assert r.handle("u", "s", "오늘 날씨 어때") is None and r.active("u", "s") is None
    assert r.handle("u", "s2", "그중 제일 빠른 건?") is None  # new chat: nothing carries over
    assert r.handle("u2", "s", "그중 제일 빠른 건?") is None  # other user


def test_reply_carries_flow_name():
    r = FlowRouter([Echo("a", "장학")])
    assert r.handle("u", "s", "장학")[1].calls["flow"] == "a"
