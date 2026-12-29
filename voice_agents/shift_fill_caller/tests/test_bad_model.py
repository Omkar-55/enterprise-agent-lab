"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# On a call that has just been dialled, before the person has confirmed who they are.
REFUSED_IN_FRESH_CALL = [
    ("shift_details", {}),
    ("book_shift", {"confirmed": True}),
    ("opt_out", {}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hello?")


def test_model_cannot_pick_who_to_call():
    from bad_model_harness import Msg, fake_brain, new_call, session_class, tool_call
    b, _ = fake_brain([Msg(tool_calls=[tool_call(1, "start_call", {"staff_id": "S2"})]), Msg(content="Sorry, who is this?")])
    s = new_call(session_class())
    _, calls = b.respond(s, "hello?")
    assert calls[0].is_error and [c["staff_id"] for c in s.st["calls"]] == ["S1"]
