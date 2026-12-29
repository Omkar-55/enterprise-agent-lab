"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('register_claim', {'confirmed': True}),
    ('arrange_tow', {'pickup': 'Outer Ring Road'}),
    ('record_details', {'type': 'collision', 'date': '2026-12-28', 'time': '21:00', 'location': 'Silk Board', 'description': 'hit', 'injuries': False, 'drivable': True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="I had an accident")
