"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import RefillCall as CallSession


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


def test_tool_loop_runs_tools_and_sees_the_normalised_text():
    b, fake = brain([
        Msg(tool_calls=[call("c1", "identify_consumer", {}), call("c2", "check_refill", {})]),
        Msg(content="Sunitaji, sabse jaldi delivery Budhvar ko. Subah ya shaam?"),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "सिलेंडर बुक करना है")
    assert reply.startswith("Sunitaji") and [c.name for c in calls] == ["identify_consumer", "check_refill"] and s.consumer_no == "4410023"
    user = fake.requests[0]["messages"][-1]["content"]
    assert "सिलेंडर" in user and "[normalised: cylinder book karna hai]" in user
    assert "Saraswati Gas Agency" in fake.requests[0]["messages"][0]["content"]


def test_policy_error_goes_back_to_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "book_refill", {"slot": "subah", "confirmed": True})]), Msg(content="Pehle consumer number?")])
    s = CallSession(caller_id=None)
    _, calls = b.respond(s, "book kar do")
    assert calls[0].is_error and "identify_consumer" in s.memory["messages"][-2]["content"] and s.books["bookings"] == []


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "book_refill", "{not json")]), Msg(content="Phir se boliye?")])
    _, calls = b.respond(CallSession(), "haan")
    assert calls[0].is_error and "valid JSON" in calls[0].result["error"]
