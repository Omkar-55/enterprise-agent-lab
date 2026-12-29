"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('confirm_pick', {'task_id': 'PK-999', 'picked_qty': 6, 'check_digits': '00'}),
    ('submit_cycle_count', {'bin': 'Z99-99', 'counted_qty': 5}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="next pick")
