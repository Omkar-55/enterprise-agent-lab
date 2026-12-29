"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('block_card', {'last4': '4821', 'reason': 'lost', 'confirmed': True}),
    ('recent_transactions', {'last4': '4821'}),
    ('raise_dispute', {'last4': '4821', 'transaction_ids': ['T101']}),
    ('order_replacement', {'last4': '4821', 'confirmed': True}),
    ('fraud_callback', {'reason': 'suspicious'}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="block my card")
