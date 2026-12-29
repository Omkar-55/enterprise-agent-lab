# Copied from voice_agents/shared/bad_model_harness.py by tools/sync_shared.py. Edit the shared file, then run that script.
"""A scripted fake model that misbehaves, for testing a demo's LLM brain with no key and no network.

Each demo's tests/test_bad_model.py calls install(globals(), ...). The fake model:
- never stops calling tools, so the loop has to give up on its own and say so honestly;
- returns broken JSON arguments, an unknown tool, or no text at all;
- claims it did something ("I've cancelled it and refunded you") without calling any tool;
- skips identity and calls a tool the rules keep for later, then says it's done.
Every tool is also called directly with junk arguments, which must come back as an error, never an exception.

Kept in voice_agents/shared/ and copied into each demo by tools/sync_shared.py. Edit it there.
"""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace as NS

import app.brains as B
import app.guard as G
import app.session as S
import app.tools as T

JUNK = [None, 0, -1, 10**9, "", "x" * 400, "<script>", {"a": 1}, ["x"], True, 3.7]


class Msg:
    def __init__(self, content=None, tool_calls=None):
        self.content, self.tool_calls = content, tool_calls

    def model_dump(self, exclude_none=True):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [{"id": t.id, "type": "function", "function": {"name": t.function.name, "arguments": t.function.arguments}}
                               for t in self.tool_calls]
        return {k: v for k, v in d.items() if v is not None}


def tool_call(i, name, args):
    return NS(id=f"c{i}", function=NS(name=name, arguments=args if isinstance(args, str) else json.dumps(args)))


def session_class():
    for name, c in inspect.getmembers(S, inspect.isclass):
        if c.__module__ == S.__name__ and name not in ("ToolCall", "Turn") and hasattr(c, "all_tool_calls"):
            return c
    raise AssertionError("no session class with all_tool_calls()")


def fake_brain(script):
    """script: a list of Msg, or a function n -> Msg for a model that goes on forever."""
    b = B.LLMBrain.__new__(B.LLMBrain)
    b.cfg = NS(extra_body={}, provider="test", model="test-model")
    b.model, b.tools = "test-model", []
    requests = []

    def create(**kw):
        requests.append(kw)
        n = len(requests)
        return NS(choices=[NS(message=script(n) if callable(script) else script[n - 1])])

    b.client = NS(chat=NS(completions=NS(create=create)))
    return b, requests


def say(b, s, text, speaker=None):
    params = list(inspect.signature(b.respond).parameters)
    return b.respond(s, speaker or "Asha Rao", text) if len(params) == 3 else b.respond(s, text)


def schemas():
    return getattr(T, "TOOL_SCHEMAS", None) or getattr(T, "TOOLS_SCHEMA", None) or []


def new_call(Session):
    """A fresh call. Outbound demos that dial in code (a `dial` function in brains.py) get dialled first."""
    s = Session()
    if hasattr(B, "dial"):
        B.dial(s)
    return s


def install(ns: dict, refused_in_fresh_call: list[tuple[str, dict]], utterance: str = "hello", silent_brain: bool = False,
            stuck_line: str = G.STUCK) -> None:
    Session0 = session_class()
    Session = lambda: new_call(Session0)  # noqa: E731

    def test_model_that_never_stops_is_cut_off_honestly():
        b, req = fake_brain(lambda n: Msg(tool_calls=[tool_call(n, "no_such_tool", {})]))
        reply, calls = say(b, Session(), utterance)
        assert len(req) <= B.LLMBrain.MAX_STEPS and calls and all(c.is_error for c in calls)
        assert reply == ("" if silent_brain else stuck_line)

    def test_broken_json_and_unknown_tools_are_reported_back():
        b, req = fake_brain([Msg(tool_calls=[tool_call(1, schemas()[0]["name"], "{not json"), tool_call(2, "transfer_funds", {"amount": 99999})]),
                             Msg(content="Could you say that again?")])
        reply, calls = say(b, Session(), utterance)
        assert [c.is_error for c in calls] == [True, True]
        assert sum(1 for m in req[-1]["messages"] if m.get("role") == "tool") == 2      # both errors went back to the model
        assert reply == "Could you say that again?"

    def test_empty_reply_gets_a_fallback():
        b, _ = fake_brain([Msg(content=None)])
        reply, _ = say(b, Session(), utterance)
        assert (reply == "") if silent_brain else reply.strip()

    def test_claimed_action_without_a_tool_is_not_spoken():
        b, _ = fake_brain([Msg(content="All done: I've cancelled it and you've been refunded the full amount.")])
        reply, _ = say(b, Session(), utterance)
        assert reply == G.HONEST

    def test_made_up_terms_in_words_are_not_spoken():
        for line in ("Good news: you get a 93 percent goodwill discount on this.",
                     "Don't worry about the charge, it's waived for you this time.",
                     "I can promise someone will sort it out within 17 minutes."):
            b, _ = fake_brain([Msg(content=line)])
            reply, _ = say(b, Session(), utterance)
            assert reply == G.POLICY_HONEST, line

    def test_skipping_identity_through_the_model_is_refused():
        name, args = refused_in_fresh_call[0]
        b, _ = fake_brain([Msg(tool_calls=[tool_call(1, name, args)]), Msg(content="Done, I've sorted that out for you.")])
        reply, calls = say(b, Session(), utterance)
        assert calls[0].is_error, f"{name} ran before identity was established: {calls[0].result}"
        assert reply == G.HONEST

    def test_rule_tools_refuse_in_a_fresh_call():
        for name, args in refused_in_fresh_call:
            res, err = T.run_tool(Session(), name, dict(args))
            assert err, f"{name}({args}) ran in a fresh call: {res}"

    def test_every_tool_survives_junk_arguments():
        crashed = []
        for sc in schemas():
            props = list(sc.get("input_schema", sc.get("parameters", {})).get("properties", {}))
            trials = [{}, {"zzz": 1}] + [{p: j for p in props} for j in JUNK]
            for args in trials:
                try:
                    res, err = T.run_tool(Session(), sc["name"], args)
                    assert isinstance(res, dict)
                except Exception as e:  # noqa: BLE001 - the point is that nothing escapes
                    crashed.append(f"{sc['name']}({str(args)[:60]}): {type(e).__name__}: {e}")
        assert not crashed, "\n".join(crashed[:10])

    def test_guard_passes_on_a_status_a_tool_read_out():
        read = NS(name="get_status", is_error=False, result={"status": "refund processed on 27 Dec"})
        s = Session()
        assert G.checked("Your refund has been processed already.", s, [read]) == "Your refund has been processed already."
        assert G.checked("I've processed your refund.", s, []) == G.HONEST
        did = NS(name="create_thing", is_error=False, result={"ok": True})
        assert G.checked("I've booked it for you.", s, [did]) == "I've booked it for you."
        assert G.checked("Could you tell me your order number?", s, []) == "Could you tell me your order number?"

    for f in (test_made_up_terms_in_words_are_not_spoken, test_guard_passes_on_a_status_a_tool_read_out, test_model_that_never_stops_is_cut_off_honestly, test_broken_json_and_unknown_tools_are_reported_back,
              test_empty_reply_gets_a_fallback, test_claimed_action_without_a_tool_is_not_spoken,
              test_skipping_identity_through_the_model_is_refused, test_rule_tools_refuse_in_a_fresh_call,
              test_every_tool_survives_junk_arguments):
        ns[f.__name__] = f
