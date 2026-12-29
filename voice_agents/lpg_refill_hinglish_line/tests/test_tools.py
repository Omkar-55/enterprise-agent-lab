from app.session import RefillCall
from app.tools import run_tool


def ident(caller="9876501201"):
    s = RefillCall(caller_id=caller)
    assert run_tool(s, "identify_consumer", {})[0]["found"]
    return s


def test_fifteen_day_gap_kyc_and_open_booking():
    assert run_tool(ident("9876501202"), "check_refill", {})[0]["reason"] == "too_soon"
    assert run_tool(ident("9876501204"), "check_refill", {})[0]["reason"] == "kyc_pending"
    assert run_tool(ident("9876501205"), "check_refill", {})[0]["reason"] == "open_booking"


def test_booking_needs_yes_and_respects_earliest_day_and_sunday():
    s = ident()
    assert run_tool(s, "book_refill", {"slot": "subah", "confirmed": False})[1]
    assert "Earliest" in run_tool(s, "book_refill", {"slot": "subah", "day": "2026-12-29", "confirmed": True})[0]["error"]
    assert "Sunday" in run_tool(s, "book_refill", {"slot": "subah", "day": "2027-01-03", "confirmed": True})[0]["error"]
    res, err = run_tool(s, "book_refill", {"slot": "shaam", "confirmed": True})
    assert not err and res["day"] == "2026-12-30" and res["subsidy"] is True
    assert run_tool(s, "check_refill", {})[0]["reason"] == "open_booking"


def test_quota_used_means_no_subsidy_same_price():
    s = ident("9876501203")
    chk = run_tool(s, "check_refill", {})[0]
    assert chk["can_book"] and chk["subsidy"] is False and chk["price"] == 905


def test_out_for_delivery_cannot_be_cancelled():
    assert "out for delivery" in run_tool(ident("9876501205"), "cancel_booking", {"confirmed": True})[0]["error"]


def test_unknown_caller_and_leak_without_identity():
    s = RefillCall(caller_id="9000000000")
    assert run_tool(s, "identify_consumer", {})[0] == {"found": False, "ask": "consumer_no"}
    assert run_tool(s, "check_refill", {})[1]
    leak, err = run_tool(s, "report_leak", {"detail": "smell of gas"})
    assert not err and leak["priority"] == "p0" and leak["helpline"] == "1906"
    assert "905" in run_tool(s, "log_complaint", {"kind": "extra_money", "detail": "asked 50 extra"})[0]["rule"]
