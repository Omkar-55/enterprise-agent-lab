from app.normalize import extract_bin, extract_numbers, words_to_numbers


def test_number_words():
    assert words_to_numbers("forty eight") == "48"
    assert words_to_numbers("one twenty") == "120"
    assert words_to_numbers("one hundred and twenty") == "120"
    assert words_to_numbers("two hundred fifty") == "250"


def test_bin_codes_from_speech():
    assert extract_bin("A twelve oh three") == "A12-03"
    assert extract_bin("bin C zero seven zero two") == "C07-02"
    assert extract_bin("at A12-03") == "A12-03"
    assert extract_bin("bin a 12 03") == "A12-03"


def test_article_a_is_not_an_aisle():
    assert extract_bin("I picked a 12 pack") is None


def test_numbers_skip_the_bin():
    assert extract_numbers("counted forty five at A12-03") == [45]
