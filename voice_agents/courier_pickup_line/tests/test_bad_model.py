"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('cancel_pickup', {'awb': 'DX4410', 'confirmed': True}),
    ('reschedule_pickup', {'awb': 'DX4410', 'slot': '2026-12-31 10:00-14:00'}),
    ('book_pickup', {'pickup_line': 'x', 'pickup_pincode': '560034', 'to_pincode': '400001', 'contents': 'books', 'weight_kg': 1, 'slot': '2026-12-30 10:00-14:00', 'confirmed': True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="cancel my pickup DX4410")
