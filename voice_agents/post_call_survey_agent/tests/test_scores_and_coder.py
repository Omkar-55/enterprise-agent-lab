import pytest

from app.coder import KeywordCoder, owning_team, redact
from app.scores import parse_resolved, parse_score


@pytest.mark.parametrize("text,lo,hi,value", [
    ("eight out of ten", 1, 5, 4), ("aath", 0, 10, 8), ("a solid nine", 0, 10, 9), ("full marks", 1, 5, 5),
    ("four stars", 1, 5, 4), ("I gave him a 7 because it took 2 visits", 0, 10, 7), ("zero", 0, 10, 0),
    ("2 out of 5", 1, 5, 2),
])
def test_spoken_scores(text, lo, hi, value):
    assert parse_score(text, lo, hi).value == value


@pytest.mark.parametrize("text,reason", [("seven or eight", "range 7-8"), ("maybe 12", "outside"), ("not sure", "no number")])
def test_unclear_scores_are_not_guessed(text, reason):
    sc = parse_score(text, 0, 10)
    assert sc.value is None and reason in sc.reason


def test_resolved_answers():
    assert [parse_resolved(t) for t in ["yes fully", "no it's still leaking", "partly", "it works for now", "hmm"]] == \
        ["yes", "no", "partial", "partial", None]


def test_coder_handles_negation():
    k = KeywordCoder()
    assert set(k.code("he was not on time and not very polite")) == {"technician_punctuality", "technician_conduct"}
    assert k.code("he wasn't late and he wasn't rude") == []
    assert "not_fixed" not in k.code("still working fine")


def test_redaction_and_team_ownership():
    assert redact("card 4111 1111 1111 1111, phone 98450 11223, OTP is 4521") == "card [card or account number], phone [phone], [code]"
    assert owning_team(["technician_punctuality", "billing_error"]) == "billing"
    assert owning_team(["safety_concern", "pricing"]) == "safety"
