from app.data import Books
from app.parse import is_ambiguous, match_item, parse_segment, split_items

ITEMS = Books().items


def test_split_multi_item_english_and_hindi():
    assert len(split_items("10 cases tea, 5 cases salt and 2 boxes atta")) == 3
    assert len(split_items("do peti chai patti aur paanch peti namak")) == 2


def test_quantities_and_units():
    assert parse_segment("do peti chai patti") == {"qty": 2, "unit": "case", "phrase": "chai patti"}
    assert parse_segment("30 packets of noodles")["unit"] == "piece"
    assert parse_segment("twenty five cases of oil")["qty"] == 25
    assert parse_segment("just the usual") is None


def test_alias_and_hindi_matching():
    assert match_item("namak", ITEMS)[0]["sku"] == "SLT-SAG-1K"
    assert match_item("washing powder", ITEMS)[0]["sku"] == "DET-BRT-1K"
    assert match_item("chai patti", ITEMS)[0]["sku"] == "TEA-PRM-1K"


def test_brand_only_is_ambiguous_but_specific_name_is_not():
    assert is_ambiguous(match_item("chaiwala", ITEMS))
    assert not is_ambiguous(match_item("chaiwala gold", ITEMS))


def test_same_breath_correction_and_misheard_numbers():
    from app.parse import apply_self_correction
    assert apply_self_correction("send 5 cases atta, no wait, make that 3") == "send 3 cases atta"
    assert parse_segment("for cases of salt")["qty"] == 4
    assert parse_segment("to cases of atta")["qty"] == 2
