from datetime import date

from app.hinglish import deva_to_roman, digit_string, hear, hindi_number, normalise

TODAY = date(2026, 12, 29)


def test_devanagari_to_roman():
    assert deva_to_roman("सिलेंडर बुक करना है") == "cylinder book karna hai"
    assert deva_to_roman("मेरा नंबर ४४१००२३") == "mera number 4410023"
    assert deva_to_roman("बेंगलुरु") == "bengaluru"          # character fallback for words not in the lexicon


def test_spelling_variants_fold():
    assert normalise("silinder buking kardo kal subha") == "cylinder booking karo kal subah"
    assert normalise("nahin nai nhi") == "nahi nahi nahi"


def test_numbers_and_digits():
    assert hindi_number("saade teen") == 3.5 and hindi_number("dhai") == 2.5 and hindi_number("paune paanch") == 4.75
    assert digit_string("chaar chaar ek shunya shunya do teen") == "4410023"
    assert digit_string("double four one zero zero two three") == "4410023"


def test_intents_days_and_style():
    h = hear("सिलेंडर बुक करना है कल सुबह", TODAY)
    assert h.intents == ["book"] and h.day == date(2026, 12, 30) and h.part == "subah" and h.style == "hi" and h.devanagari
    assert hear("gas ki badbu aa rahi hai", TODAY).intents[0] == "leak"
    assert hear("I want to book a refill", TODAY).style == "en"
    assert hear("हाँ जी ठीक है", TODAY).yes and hear("नहीं अभी नहीं", TODAY).no
