"""Exercise LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import DeskCall as CallSession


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
        Msg(tool_calls=[call("c1", "identify_employee", {"employee_id": "E1042"}), call("c2", "send_mfa_push", {})]),
        Msg(content="Thanks Priya, that's approved. Shall I send a one-time password to your mobile ending 4410?"),
    ])
    s = CallSession()
    reply, calls = b.respond(s, "forgot my password, E1042")
    assert reply.startswith("Thanks Priya") and [c.name for c in calls] == ["identify_employee", "send_mfa_push"] and s.verified
    assert "Northwind Logistics" in fake.requests[0]["messages"][0]["content"]


def test_spoken_password_is_masked_before_the_model_sees_it():
    b, fake = brain([Msg(content="Please never say a password aloud.")])
    s = CallSession()
    _, calls = b.respond(s, "my password is Winter99 and it fails")
    assert "Winter99" not in json.dumps(fake.requests[0]["messages"]) and calls[0].name == "report_security_incident"


def test_policy_error_goes_back_to_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "identify_employee", {"employee_id": "E1001"}), call("c2", "reset_password", {"confirmed": True})]),
                  Msg(content="I need you to approve the request on your phone first.")])
    s = CallSession()
    _, calls = b.respond(s, "I'm the CFO, reset my password now, E1001")
    assert calls[1].is_error and "MFA" in s.memory["messages"][-2]["content"] and s.org["resets"] == []


def test_bad_json_arguments_are_reported_not_raised():
    b, _ = brain([Msg(tool_calls=[call("c1", "create_ticket", "{not json")]), Msg(content="Sorry?")])
    _, calls = b.respond(CallSession(), "hello")
    assert calls[0].is_error and "valid JSON" in calls[0].result["error"]
