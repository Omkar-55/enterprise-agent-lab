"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import OrderCall as CallSession


class Msg:
    def __init__(self, content=None, tool_calls=None):
        self.content, self.tool_calls = content, tool_calls

    def model_dump(self, exclude_none=True):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [{"id": t.id, "type": "function", "function": {"name": t.function.name, "arguments": t.function.arguments}} for t in self.tool_calls]
        return {k: v for k, v in d.items() if v is not None}


def call(id_, name, args):
    return NS(id=id_, function=NS(name=name, arguments=json.dumps(args) if isinstance(args, dict) else args))


class FakeCompletions:
    def __init__(self, msgs):
        self.msgs, self.requests = list(msgs), []

    def create(self, **kw):
        self.requests.append(kw)
        return NS(choices=[NS(message=self.msgs.pop(0))])


def brain(msgs):
    b = LLMBrain.__new__(LLMBrain)
    b.cfg = NS(extra_body={})
    b.model = "test-model"
    b.tools = []
    b.cfg = NS(extra_body={})
    fake = FakeCompletions(msgs)
    b.client = NS(chat=NS(completions=fake))
    return b, fake


def test_tool_loop_runs_tools_and_returns_final_text():
    b, fake = brain([
        Msg(tool_calls=[call("c1", "search_catalog", {"query": "namak"})]),
        Msg(tool_calls=[call("c2", "set_cart_line", {"sku": "SLT-SAG-1K", "cases": 5})]),
        Msg(content="5 cases salt, 4,200 rupees. Shall I place it?"),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "paanch peti namak")
    assert reply.startswith("5 cases salt") and s.cart == {"SLT-SAG-1K": 5}
    assert [c.name for c in calls] == ["search_catalog", "set_cart_line"]
    roles = [m["role"] for m in s.memory["messages"]]
    assert roles == ["assistant", "user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert fake.requests[0]["messages"][0]["role"] == "system"


def test_policy_error_goes_back_to_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "place_order", {"confirmed": True})]), Msg(content="Your cart is empty.")])
    s = CallSession()
    _, calls = b.respond(s, "place it")
    assert calls[0].is_error and "empty" in s.memory["messages"][3]["content"] and not s.books.orders


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "search_catalog", "{not json")]), Msg(content="Could you repeat that?")])
    reply, calls = b.respond(CallSession(), "hi")
    assert calls[0].is_error and reply == "Could you repeat that?"


def test_parallel_tool_calls_each_get_a_result():
    b, _ = brain([
        Msg(tool_calls=[call("a", "search_catalog", {"query": "atta"}),
                        call("b", "search_catalog", {"query": "salt"})]),
        Msg(content="Done."),
    ])
    s = CallSession()
    b.respond(s, "x")
    tool_msgs = [m for m in s.memory["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"]
