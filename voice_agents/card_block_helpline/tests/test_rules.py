"""Card helpline rules held in the tool layer, whatever the brain says."""

from app.brains import mask_card_numbers
from app.session import CardCall
from app.tools import run_tool


def test_block_needs_cardholder_card_and_yes():
    s = CardCall()
    assert run_tool(s, "block_card", {"last4": "4821", "reason": "lost", "confirmed": True})[1]       # not identified
    run_tool(s, "identify_cardholder", {})
    assert run_tool(s, "block_card", {"last4": "1234", "reason": "lost", "confirmed": True})[1]
    assert run_tool(s, "block_card", {"last4": "4821", "reason": "lost", "confirmed": False})[1]
    assert not run_tool(s, "block_card", {"last4": "4821", "reason": "lost", "confirmed": True})[1]
    assert run_tool(s, "block_card", {"last4": "4821", "reason": "lost", "confirmed": True})[0]["already_blocked"]
    assert run_tool(s, "lock_card", {"last4": "4821"})[1]                                             # blocked can't be locked


def test_unknown_number_must_be_registered():
    s = CardCall(caller_id="9900000000")
    assert run_tool(s, "identify_cardholder", {})[1]
    assert not run_tool(s, "identify_cardholder", {"mobile": "98111 00001"})[1] and s.customer == "9811100001"


def test_transactions_disputes_and_replacements_need_full_verification():
    s = CardCall()
    run_tool(s, "identify_cardholder", {})
    for name, args in (("recent_transactions", {"last4": "4821"}), ("raise_dispute", {"last4": "4821", "transaction_ids": ["T101"]}),
                       ("order_replacement", {"last4": "4821", "confirmed": True})):
        assert "verification" in run_tool(s, name, args)[0]["error"]
    assert run_tool(s, "verify_cardholder", {"birth_year": 1991, "pincode": "560038"})[1]
    assert not run_tool(s, "verify_cardholder", {"birth_year": 1990, "pincode": "560038"})[1]
    r, _ = run_tool(s, "raise_dispute", {"last4": "4821", "transaction_ids": ["T101", "T102"]})
    assert r["total"] == 43498 and not r["fraud_team"] and s.st["customers"]["9811100001"]["cards"]["4821"]["status"] == "blocked"
    r, _ = run_tool(s, "order_replacement", {"last4": "4821", "confirmed": True})
    assert r["fee"] == 0 and "Indiranagar" in r["to"]                                                 # fraud: no fee, registered address


def test_big_disputes_flag_the_fraud_team():
    s = CardCall(caller_id="9811100002")
    run_tool(s, "identify_cardholder", {})
    run_tool(s, "verify_cardholder", {"birth_year": 1985, "pincode": "400053"})
    assert run_tool(s, "raise_dispute", {"last4": "5150", "transaction_ids": ["T201", "T202", "T203"]})[0]["fraud_team"]


def test_card_numbers_and_otps_are_masked():
    t, hit = mask_card_numbers("my card is 4111 2222 3333 4821 and the OTP is 482913")
    assert hit and "4111" not in t and "482913" not in t and t.count("4821") == 1
    assert mask_card_numbers("block the card ending 4821")[1] is False
