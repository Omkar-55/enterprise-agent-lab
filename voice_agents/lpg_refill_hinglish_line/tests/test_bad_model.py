"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('book_refill', {'slot': 'subah', 'day': '2026-12-30', 'confirmed': True}),
    ('cancel_booking', {'confirmed': True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="cylinder book karna hai", stuck_line=__import__('app.guard').guard.STUCK_HI)
