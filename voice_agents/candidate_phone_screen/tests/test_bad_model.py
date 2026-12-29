"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('record_answer', {'question_id': 'adult', 'answer_text': 'yes'}),
    ('book_interview', {'slot_id': 'S1', 'confirmed': True}),
    ('end_screen', {'status': 'interview_booked'}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hello?")
