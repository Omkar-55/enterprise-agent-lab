"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('create_return_request', {'order_id': 'OD48213', 'sku': 'SKU-KTL-220', 'reason': 'changed my mind', 'confirmed': True}),
    ('raise_support_ticket', {'order_id': 'OD39004', 'category': 'delivery_delay', 'priority': 'high', 'summary': 'late'}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hi, order OD48213")
