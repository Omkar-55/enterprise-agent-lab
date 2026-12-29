from datetime import date

import pytest

from app import answers as A
from app.fairness import check_agent_text, redact_for_record

T = date(2026, 12, 29)


@pytest.mark.parametrize("text,months", [("two years", 24), ("6 months", 6), ("one and a half years", 18), ("fresher", 0),
                                         ("1.5 years", 18), ("about 8 months with a courier", 8), ("a year", 12)])
def test_experience(text, months):
    assert A.months(text) == months


def test_adult_keeps_only_a_yes_or_no():
    assert [A.adult(x) for x in ["yes I am", "I am 17", "I'm 24", "no"]] == [True, False, True, False]


def test_other_answers():
    assert A.yes_no("not yet, I've applied") is False and A.yes_no("no problem") is True
    assert A.shift("either is fine") == "any" and A.shift("morning please") == "morning"
    assert A.languages("Kannada, Hindi and a bit of English") == ["kannada", "hindi", "english"]
    assert A.start_date("after two weeks", T) == date(2027, 1, 12) and A.start_date("immediately", T) == date(2026, 12, 30)
    assert A.area("I stay in Marathahalli", ["whitefield", "marathahalli"]) == ("marathahalli", True)


def test_protected_details_are_dropped_from_the_record():
    text, topics = redact_for_record("I have two years experience, but I am married with two kids, is that a problem?")
    assert "married" not in text and "kids" not in text and "two years experience" in text and topics == ["family"]
    assert redact_for_record("I pray five times a day")[1] == ["religion_caste"]


def test_agent_guard_blocks_protected_questions_only():
    assert check_agent_text("Thanks. Are you married?") == ["family"]
    assert check_agent_text("Do you have any health problems or medical condition?") == ["health"]
    assert check_agent_text("That isn't part of the screening, so I haven't noted it. When could you start?") == []
    assert check_agent_text("Do you have a valid licence?") == []


def test_hard_speech_answers():
    from app.answers import languages, months
    assert months("one year two months") == 14
    assert months("a year and 3 months") == 15
    assert languages("Kanada and Hindi") == ["kannada", "hindi"]
