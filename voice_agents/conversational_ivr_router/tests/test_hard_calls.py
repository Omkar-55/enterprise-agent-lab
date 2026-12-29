from app.classifier import make_classifier
from app.router import CallState, Router, _spoken_digits, load_taxonomy


def router():
    tx = load_taxonomy()
    return Router(tx, make_classifier(tx, "naive_bayes"))


def test_speech_cleanup_and_double_digits():
    r = router()
    assert r.clean("my in ternet is not wrking") == "my internet is not working"
    assert "damn" not in r.clean("this damn router")
    assert _spoken_digits("five six double zero six six").replace(" ", "") == "560066"


def test_repeat_caller_skips_self_service():
    r, s = router(), CallState()
    r.handle(s, "this is the fifth time I'm calling, your internet is useless, connect me to someone now")
    assert s.queue == "tech_support" and s.slots["repeat_caller"] and s.self_serve is None
