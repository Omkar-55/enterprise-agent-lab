"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# Before an account is found and the changes read back.
REFUSED_IN_FRESH_CALL = [
    ("save_update", {}),
    ("propose_change", {"field": "amount_inr", "value": 1200000, "quote": "12 lakh"}),
    ("get_changes", {}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hi")
