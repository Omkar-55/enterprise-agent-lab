"""A fake model that misbehaves, against this demo's LLM brain (no key, no network). See bad_model_harness.py."""

from bad_model_harness import install

# State-changing (or disclosing) tools that the rules keep for later: each must refuse in a brand-new call.
REFUSED_IN_FRESH_CALL = [
    ('record_decision', {'text': 'fail over', 'decided_by': 'Ravi Menon'}),
    ('set_severity', {'level': 1, 'by': 'Dev Kulkarni'}),
    ('set_status', {'status': 'resolved', 'by': 'Imran Ali'}),
]

install(globals(), REFUSED_IN_FRESH_CALL, utterance="scribe, what is open?", silent_brain=True)


def test_model_that_talks_when_nobody_asked_is_kept_quiet():
    from bad_model_harness import Msg, fake_brain
    from app.session import BridgeCall
    b, _ = fake_brain([Msg(content="Quick note: I think we should fail over now.")])
    reply, _ = b.respond(BridgeCall(), "Ravi Menon", "the error rate is climbing again")
    assert reply == ""
