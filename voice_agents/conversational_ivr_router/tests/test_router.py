import json
from types import SimpleNamespace as NS

from app.classifier import LLMClassifier, NaiveBayesClassifier, Prediction, tokens
from app.router import CallState, Router, load_taxonomy

TX = load_taxonomy()


class Fixed:
    """Classifier stub that returns scripted predictions, to test routing policy in isolation."""
    name = "fixed"

    def __init__(self, *preds):
        self.preds = list(preds)

    def predict(self, text):
        intent, conf, ranked = self.preds.pop(0)
        return Prediction(intent, conf, ranked, "fixed")


def run(router, *lines):
    s = CallState()
    replies = [router.handle(s, line) for line in lines if not s.ended]
    return s, replies


def test_confident_intent_routes_to_its_queue():
    s, _ = run(Router(TX, Fixed(("cancel_service", 0.9, [("cancel_service", 0.9)]))), "cancel")
    assert s.outcome == "routed" and s.queue == "retention"


def test_low_confidence_asks_an_either_or_question():
    r = Router(TX, Fixed(("billing_query", 0.4, [("billing_query", 0.4), ("payment_issue", 0.35)])))
    s, replies = run(r, "something about money")
    assert s.outcome is None and s.candidates == ["billing_query", "payment_issue"]
    assert "a question about your bill" in replies[0] and "a payment problem" in replies[0]


def test_answer_to_clarifying_question_is_understood_without_reclassifying():
    r = Router(TX, Fixed(("billing_query", 0.4, [("billing_query", 0.4), ("payment_issue", 0.35)])))
    s, _ = run(r, "something about money", "the second one")
    assert s.queue == "billing" and s.intent == "payment_issue"


def test_zero_out_after_max_clarifications():
    low = ("plan_upgrade", 0.2, [("plan_upgrade", 0.2), ("billing_query", 0.1)])
    s, _ = run(Router(TX, Fixed(low, low, low)), "hmm", "hmm", "hmm")
    assert s.outcome == "zero_out" and s.queue == "general"


def test_urgent_routes_even_at_low_confidence():
    s, replies = run(Router(TX, Fixed(("safety_hazard", 0.32, [("safety_hazard", 0.32)]))), "wire")
    assert s.outcome == "urgent" and s.queue == "field_emergency" and "112" in replies[0]


def test_agent_request_gets_one_chance_to_capture_reason():
    r = Router(TX, Fixed(("speak_to_agent", 0.9, [("speak_to_agent", 0.9)]), ("relocation", 0.8, [("relocation", 0.8)])))
    s, _ = run(r, "agent", "moving house")
    assert s.queue == "service_requests"


def test_handoff_carries_everything_heard():
    s, _ = run(Router(TX, NaiveBayesClassifier(TX)), "i want to cancel my broadband")
    h = s.handoff()
    assert h["queue"] == "retention" and h["caller_said"] == ["i want to cancel my broadband"]


def test_outage_self_service_contains_the_call():
    s, replies = run(Router(TX, NaiveBayesClassifier(TX)), "no internet since morning", "five six zero zero six six")
    assert s.outcome == "contained" and s.slots["pin_code"] == "560066" and "Whitefield" in replies[-1]


def test_reboot_failure_routes_with_reason():
    s, _ = run(Router(TX, NaiveBayesClassifier(TX)), "netflix keeps buffering", "done", "no still slow")
    assert s.queue == "tech_support" and "Reboot" in s.route_reason


def test_tokens_normalise_speech_and_hinglish():
    assert "internet" in tokens("my net is slow") and "cancel" in tokens("connection band karna hai")


def _llm(payload):
    c = LLMClassifier.__new__(LLMClassifier)
    c.taxonomy, c.model, c.cfg, c.intent_text = TX, "t", NS(extra_body={}), ""
    c.client = NS(chat=NS(completions=NS(create=lambda **k: NS(choices=[NS(message=NS(content=payload))]))))
    return c


def test_llm_classifier_parses_and_guards_invented_intents():
    p = _llm(json.dumps({"intent": "relocation", "confidence": 0.82, "runner_up": "new_connection"})).predict("moving")
    assert p.intent == "relocation" and p.confidence == 0.82 and p.ranked[1][0] == "new_connection"
    p = _llm(json.dumps({"intent": "refund_request", "confidence": 0.99})).predict("x")
    assert p.intent == "out_of_scope" and p.confidence == 0.0  # never routed on a made-up intent
    p = _llm('Sure! {"intent": "billing_query", "confidence": "0.7"}').predict("x")
    assert p.intent == "billing_query" and p.confidence == 0.7
