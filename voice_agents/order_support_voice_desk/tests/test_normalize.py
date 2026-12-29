from app.normalize import extract_last4, extract_order_id, spoken_digits_to_numerals


def test_spoken_digits_become_numerals():
    assert spoken_digits_to_numerals("four eight two one three") == "48213"


def test_ambiguous_words_left_alone_in_prose():
    assert spoken_digits_to_numerals("I want to return it for my mom") == "I want to return it for my mom"


def test_oh_counts_inside_a_digit_run():
    assert spoken_digits_to_numerals("three nine oh oh four") == "39004"


def test_order_id_variants():
    for text in ["OD48213", "o d 4 8 2 1 3", "order number 48213", "oh dee four eight two one three", "OD-48213"]:
        assert extract_order_id(text) == "OD48213", text


def test_bare_number_can_be_disabled():
    assert extract_order_id("my phone ends 12345", allow_bare=False) is None


def test_last_four_phrase_does_not_eat_digits():
    assert extract_last4("OD39004, last four 7890", exclude="OD39004") == "7890"
    assert extract_last4("the last four digits are seven eight nine zero") == "7890"


def test_hard_speech_cases():
    from app.normalize import extract_last4, extract_order_id
    assert extract_order_id("OD48231, sorry no, I mean OD48213") == "OD48213"
    assert extract_order_id("or the four eight two one three") == "OD48213"
    assert extract_last4("twenty three forty five") == "2345"
