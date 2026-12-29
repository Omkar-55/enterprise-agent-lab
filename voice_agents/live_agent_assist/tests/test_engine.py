import json
from datetime import date
from types import SimpleNamespace as NS

from app.engine import AssistEngine, AssistState, LLMIntents
from app.entities import extract, mask_cards, spoken_digits
from app.retrieval import KB
from app.summary import template_summary, wrap_up

T = date(2026, 12, 29)


def types(events):
    return [(e.type, e.key) for e in events]


def test_spoken_digits_and_fields():
    assert spoken_digits("four one zero two double three eight seven") == "41023387"
    assert spoken_digits("four one um zero two") == "4102"
    assert extract("moving out on the 15th of January to 560066", T) == {"new_pin": "560066", "move_date": "2027-01-15"}
    assert extract("7 7 1 0 2 9 4 5", T, asked="account_number") == {"account_number": "BP77102945"}
    assert extract("Maybe 1500 rupees", T, asked="affordable_amount") == {"affordable_amount": 1500}
    assert "amount" not in extract("the unit rate is 7.40 rupees per unit", T)


def test_card_numbers_are_masked():
    text, hit = mask_cards("my card is 4111 1111 1111 1234 thanks")
    assert hit and "4111" not in text and text.endswith("1234 thanks")
    assert mask_cards("my account is 41023387") == ("my account is 41023387", False)


def test_kb_prefers_articles_for_the_active_need():
    kb = KB()
    assert {c["id"] for c in kb.search("bill of 6400 rupees and I can't afford it", ["payment_difficulty"])} <= {"KB-102", "KB-103", "KB-107"}
    assert kb.search("I want to make a complaint")[0]["id"] == "KB-109"


def test_disclosure_checklist_and_closing_nudge():
    eng, s = AssistEngine(), AssistState()
    eng.on_utterance(s, "customer", "I'd like to switch to you, do you have a green plan?")
    assert s.required == {"cooling_off": False, "new_tariff_terms": False}
    eng.on_utterance(s, "agent", "The unit rate is 7.40 rupees per unit")
    ev = eng.on_utterance(s, "agent", "Thank you for calling, have a good day")
    assert types(ev) == [("missing", "cooling_off")]
    assert eng.on_utterance(s, "agent", "Goodbye") == []          # one nudge, not one per sentence


def test_complaint_must_be_logged():
    eng, s = AssistEngine(), AssistState()
    assert ("complaint", "log_complaint") in types(eng.on_utterance(s, "customer", "This is unacceptable, I want to complain"))
    assert ("complaint_logged", "log_complaint") in types(eng.on_utterance(s, "agent", "I've logged a complaint, reference CMP-2026-0099"))
    assert "Log the complaint" not in " ".join(wrap_up(s)["follow_ups"])


def test_vulnerability_never_registers_by_itself():
    eng, s = AssistEngine(), AssistState()
    ev = eng.on_utterance(s, "customer", "my father is on dialysis at home")
    assert ("vulnerability", "medical_equipment") in types(ev) and "consent" in ev[0].text
    assert "record whether the customer consented" in " ".join(wrap_up(s)["follow_ups"])


def test_escalation_on_falling_sentiment_and_abuse():
    eng, s = AssistEngine(), AssistState()
    for line in ["this is the third time, I'm frustrated", "nobody helps, it's useless", "honestly this is ridiculous"]:
        ev = eng.on_utterance(s, "customer", line)
    assert ("escalation", "falling_sentiment") in types(ev)
    s2 = AssistState()
    assert ("escalation", "abuse") in types(eng.on_utterance(s2, "customer", "just fix it you idiot"))


def test_silence_detection():
    eng, s = AssistEngine(), AssistState()
    eng.on_utterance(s, "agent", "Let me check", 10)
    assert ("silence", "dead_air") in types(eng.on_utterance(s, "agent", "Thanks for waiting", 45))


def test_summary_uses_only_captured_facts():
    eng, s = AssistEngine(), AssistState()
    eng.on_utterance(s, "customer", "I'm moving house, the new pin is 560066")
    text = template_summary(s)
    assert "moving home" in text and "560066" in text and "Not covered" in text


class _Fake:
    def __init__(self, content):
        self.content = content
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        self.kw = kw
        return NS(choices=[NS(message=NS(content=self.content))])


def test_llm_intents_drops_unknown_keys_and_bad_json():
    det = LLMIntents(_Fake(json.dumps({"intents": ["bill_dispute", "invented", "payment_difficulty"]})), "m")
    assert det.detect("my bill is far more than usual and I can't pay it", []) == ["bill_dispute", "payment_difficulty"]
    assert LLMIntents(_Fake("not json"), "m").detect("x", []) == []
    eng, s = AssistEngine(intents=LLMIntents(_Fake(json.dumps({"intents": ["outage"]})), "m")), AssistState()
    assert ("intent", "outage") in types(eng.on_utterance(s, "customer", "everything went dark"))
