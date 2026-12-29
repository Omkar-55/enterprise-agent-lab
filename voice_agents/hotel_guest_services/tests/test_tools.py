from datetime import datetime, time

from app.brains import parse_allergies, parse_items
from app.clock import parse_clock
from app.data import H
from app.session import GuestCall
from app.tools import run_tool


def verified(room="304", surname="Sharma", **kw):
    s = GuestCall(room=room, **kw)
    assert run_tool(s, "verify_guest", {"surname": surname})[0]["verified"]
    return s


def test_clock_parsing():
    assert parse_clock("half past six") == time(6, 30)
    assert parse_clock("6:30 tomorrow morning", default_pm=True) == time(6, 30)
    assert parse_clock("until two", default_pm=True) == time(14, 0)
    assert parse_clock("quarter to seven") == time(6, 45)
    assert parse_clock("8 tonight") == time(20, 0)
    assert parse_clock("I need some towels") is None


def test_menu_and_allergy_parsing():
    day = H["menu"]["day"]
    assert parse_items("two masala dosas and a filter coffee", day) == [{"name": "masala dosa", "qty": 2}, {"name": "filter coffee", "qty": 1}]
    assert parse_items("fresh towels please", day) == []
    assert parse_allergies("I'm allergic to cashews and prawns") == ["nuts", "shellfish"]
    assert parse_allergies("no nuts please") == ["nuts"]


def test_late_checkout_follows_occupancy_and_loyalty():
    full = run_tool(GuestCall(room="512"), "check_late_checkout", {"until": "1 pm"})[0]
    assert full["high_occupancy"] and full["best_fit"] is None and full["fallback"]
    gold = run_tool(GuestCall(room="304"), "check_late_checkout", {"until": "4 pm"})[0]
    assert [o["fee"] for o in gold["options"]] == [0, 1500, 3000] and gold["best_fit"]["fee"] == 3000


def test_booking_needs_verification_and_yes():
    s = GuestCall(room="304")
    assert run_tool(s, "book_late_checkout", {"until": "2 pm", "confirmed": True})[1]
    s = verified()
    assert run_tool(s, "book_late_checkout", {"until": "2 pm", "confirmed": False})[1]
    res, err = run_tool(s, "book_late_checkout", {"until": "2 pm", "confirmed": True})
    assert not err and res["fee"] == 1500 and s.hotel["folio"][0]["amount"] == 1500


def test_prepaid_room_is_never_charged():
    s = verified("512", "Nair")
    res, _ = run_tool(s, "place_order", {"items": [{"name": "filter coffee", "qty": 2}], "confirmed": True})
    assert res["settle"] == "pay_at_desk_or_on_delivery" and s.hotel["folio"] == []


def test_allergen_and_menu_period_rules():
    s = verified()
    assert "contains nuts" in run_tool(s, "place_order", {"items": [{"name": "chicken xacuti"}], "allergies": ["nuts"]})[0]["error"]
    night = verified(now=datetime(2026, 12, 29, 23, 30))
    assert "night menu" in run_tool(night, "place_order", {"items": [{"name": "masala dosa"}]})[0]["error"]


def test_urgent_fault_and_emergency():
    s = GuestCall(room="209")
    res, _ = run_tool(s, "report_fault", {"description": "water leaking from the ceiling"})
    assert res["priority"] == "urgent" and res["sla_min"] == 15 and res["offer_room_move"]
    res, _ = run_tool(s, "emergency", {"description": "chest pain"})
    assert res["priority"] == "p0"


def test_privacy_same_reply_either_way():
    s = GuestCall(room=None)
    assert not run_tool(s, "guest_lookup", {"name": "Mr Sharma"})[0]["disclose"]
    a = run_tool(s, "leave_message", {"for_name": "Mr Sharma", "message": "call home"})[0]["say"]
    b = run_tool(s, "leave_message", {"for_name": "Mr Nobody", "message": "call home"})[0]["say"]
    assert a == b


def test_outside_line_needs_room_and_surname():
    s = GuestCall(room=None)
    assert run_tool(s, "request_housekeeping", {"items": ["towels"]})[1]
    assert not run_tool(s, "verify_guest", {"surname": "Kapoor", "room": "209"})[0]["verified"] is False
