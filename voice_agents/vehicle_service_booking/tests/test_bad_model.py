"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('book_appointment', {'slot_id': '202612300900-G1-T1', 'services': ['periodic_service'], 'pickup': True, 'confirmed': True}),
    ('cancel_booking', {'booking_id': 'BK-9004', 'confirmed': True}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="cancel my booking")
