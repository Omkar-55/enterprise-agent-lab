"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import PickupCall as CallSession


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
        Msg(tool_calls=[call("c1", "check_contents", {"contents": "books"}), call("c2", "check_pincode", {"pincode": "400001"})]),
        Msg(content="Books to Mumbai, fine. How heavy is it?"),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "books to 400001")
    assert reply.startswith("Books to Mumbai") and [c.name for c in calls] == ["check_contents", "check_pincode"] and calls[1].result["city"] == "Mumbai"
    assert "Dakshin Express" in fake.requests[0]["messages"][0]["content"]


def test_rule_error_goes_back_to_model():
    args = {"pickup_line": "x", "pickup_pincode": "560034", "to_pincode": "400001", "contents": "books", "weight_kg": 1,
            "slot": "2026-12-30 10:00-14:00", "confirmed": True}
    b, _ = brain([Msg(tool_calls=[call("c1", "book_pickup", args)]), Msg(content="What is in the parcel?")])
    s = CallSession()
    _, calls = b.respond(s, "book it")
    assert calls[0].is_error and "contents" in s.memory["messages"][-2]["content"] and s.st["bookings"] == []


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "quote", "{not json")]), Msg(content="Sorry?")])
    _, calls = b.respond(CallSession(), "hello")
    assert calls[0].is_error and "valid JSON" in calls[0].result["error"]
