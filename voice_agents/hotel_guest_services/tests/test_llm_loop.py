"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import GuestCall as CallSession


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
        Msg(tool_calls=[call("c1", "request_housekeeping", {"items": ["towels"]})]),
        Msg(content="Housekeeping will bring towels within 20 minutes."),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "towels please")
    assert reply.startswith("Housekeeping") and s.hotel["tickets"][0]["department"] == "housekeeping"
    assert [c.name for c in calls] == ["request_housekeeping"]
    roles = [m["role"] for m in s.memory["messages"]]
    assert roles == ["assistant", "user", "assistant", "tool", "assistant"]
    assert fake.requests[0]["messages"][0]["role"] == "system" and "room 304" in fake.requests[0]["messages"][0]["content"]


def test_policy_error_goes_back_to_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "book_late_checkout", {"until": "2 pm", "confirmed": True})]), Msg(content="Could I have your surname?")])
    s = CallSession()
    _, calls = b.respond(s, "late checkout at 2")
    assert calls[0].is_error and "verify_guest" in s.memory["messages"][3]["content"] and s.hotel["folio"] == []


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "place_order", "{not json")]), Msg(content="Could you repeat that?")])
    reply, calls = b.respond(CallSession(), "hi")
    assert calls[0].is_error and reply == "Could you repeat that?"


def test_parallel_tool_calls_each_get_a_result():
    b, _ = brain([
        Msg(tool_calls=[call("a", "verify_guest", {"surname": "Sharma"}),
                        call("b", "schedule_wakeup", {"time_text": "6:30 tomorrow"})]),
        Msg(content="Thanks."),
    ])
    s = CallSession()
    b.respond(s, "Sharma, and a wake-up at 6:30")
    tool_msgs = [m for m in s.memory["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"] and s.verified and s.hotel["wakeups"]
