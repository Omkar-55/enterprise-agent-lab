"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# Before anything is recorded or anyone has agreed to take the call.
REFUSED_IN_FRESH_CALL = [
    ("connect_caller", {}),
    ("brief_colleague", {}),
    ("check_line", {}),
    ("book_callback", {"slot": "today 4:00 to 4:30 pm"}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="hello?")
