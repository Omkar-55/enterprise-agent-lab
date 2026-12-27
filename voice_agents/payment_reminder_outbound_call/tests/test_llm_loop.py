"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import CallSession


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
        Msg(tool_calls=[call("c1", "verify_identity", {"name_confirmed": True, "birth_year": "1991"})]),
        Msg(tool_calls=[call("c2", "get_account_summary", {})]),
        Msg(content="Thanks Rahul, 18,600 rupees was due on December 24."),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "yes it's me, born 1991")
    assert reply.startswith("Thanks Rahul")
    assert [c.name for c in calls] == ["verify_identity", "get_account_summary"]
    roles = [m["role"] for m in s.memory["messages"]]
    # history starts with the scripted opening line the customer already heard
    assert roles == ["assistant", "user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert fake.requests[0]["messages"][0]["role"] == "system"


def test_policy_error_goes_back_to_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "get_account_summary", {})]), Msg(content="Could you confirm your year of birth?")])
    s = CallSession()
    _, calls = b.respond(s, "how much do I owe")
    assert calls[0].is_error and "not verified" in s.memory["messages"][3]["content"]


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "verify_identity", "{not json")]), Msg(content="Could you repeat that?")])
    reply, calls = b.respond(CallSession(), "hi")
    assert calls[0].is_error and reply == "Could you repeat that?"


def test_parallel_tool_calls_each_get_a_result():
    b, _ = brain([
        Msg(tool_calls=[call("a", "verify_identity", {"name_confirmed": True, "birth_year": "1991"}),
                        call("b", "get_account_summary", {})]),
        Msg(content="Done."),
    ])
    s = CallSession()
    b.respond(s, "x")
    tool_msgs = [m for m in s.memory["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"]
