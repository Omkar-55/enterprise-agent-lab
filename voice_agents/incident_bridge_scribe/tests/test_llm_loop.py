"""LLMBrain's tool loop against a fake OpenAI-compatible client (no network, no key)."""

import json
from types import SimpleNamespace as NS

from app.brains import LLMBrain
from app.session import BridgeCall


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


def brain(msgs):
    b = LLMBrain.__new__(LLMBrain)
    b.cfg, b.model, b.tools = NS(extra_body={}), "test-model", []
    q = list(msgs)
    requests = []
    b.client = NS(chat=NS(completions=NS(create=lambda **kw: (requests.append(kw), NS(choices=[NS(message=q.pop(0))]))[1])))
    return b, requests


def test_silent_reply_records_but_says_nothing():
    b, req = brain([Msg(tool_calls=[call("c1", "add_action", {"task": "pull gateway logs", "owner": "Ravi"})]), Msg(content="SILENT")])
    s = BridgeCall()
    reply, calls = b.respond(s, "Ravi", "I'll pull the gateway logs")
    assert reply == "" and s.st["actions"][0]["owner"] == "Ravi Menon"
    assert "[Ravi Menon (payments on-call)" in req[0]["messages"][-1]["content"]


def test_rule_error_goes_back_to_the_model():
    b, _ = brain([Msg(tool_calls=[call("c1", "record_decision", {"text": "fail over", "decided_by": "Dev"})]), Msg(content="SILENT")])
    s = BridgeCall()
    _, calls = b.respond(s, "Dev", "let's fail over")
    assert calls[0].is_error and s.st["decisions"] == [] and "incident commander" in s.memory["messages"][-2]["content"]


def test_bad_json_is_reported():
    b, _ = brain([Msg(tool_calls=[call("c1", "open_items", "{nope")]), Msg(content="Two items are open.")])
    reply, calls = b.respond(BridgeCall(), "Asha", "scribe, what's open?")
    assert calls[0].is_error and reply == "Two items are open."
