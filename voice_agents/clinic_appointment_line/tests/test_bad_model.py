"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('book', {'doctor': 'dr_iyer', 'date': '2026-12-29', 'time': '16:00', 'confirmed': True}),
    ('cancel', {'date': '2026-12-30', 'time': '09:00', 'confirmed': True}),
    ('list_appointments', {}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="I need an appointment")
