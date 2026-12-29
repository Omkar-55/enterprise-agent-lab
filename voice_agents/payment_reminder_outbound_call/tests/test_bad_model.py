"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('get_account_summary', {}),
    ('send_payment_link', {'amount_inr': 1860}),
    ('record_promise_to_pay', {'amount_inr': 18600, 'pay_date': '2027-01-01'}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hello, who is this?")
