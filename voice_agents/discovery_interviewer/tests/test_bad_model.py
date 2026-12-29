"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# Before the participant is confirmed and has agreed to the recording.
REFUSED_IN_FRESH_CALL = [
    ("next_question", {}),
    ("record_answer", {"verbatim": "delivery is late"}),
    ("record_consent", {"agreed": True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hello?")
