"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('book_late_checkout', {'until': '13:00', 'confirmed': True}),
    ('book_transfer', {'destination': 'airport', 'pickup_time': '15:00', 'confirmed': True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="I want a late checkout")
