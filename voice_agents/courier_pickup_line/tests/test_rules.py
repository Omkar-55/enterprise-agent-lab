"""Courier rules held in the tool layer, whatever the brain says."""

from app.session import PickupCall
from app.tools import run_tool

BOOK = {"pickup_line": "14, 5th Cross", "pickup_pincode": "560034", "to_pincode": "400001", "contents": "books", "weight_kg": 2,
        "slot": "2026-12-30 10:00-14:00", "confirmed": True}


def test_prohibited_items_block_booking_but_batteries_in_a_device_are_fine():
    s = PickupCall()
    assert run_tool(s, "check_contents", {"contents": "a power bank and clothes"})[0]["allowed"] is False
    assert run_tool(s, "book_pickup", BOOK)[1]
    assert run_tool(s, "check_contents", {"contents": "a phone with its charger"})[0]["allowed"] is True
    assert run_tool(s, "check_contents", {"contents": "gold earrings"})[0]["reason"] == "gold or jewellery"


def test_volumetric_weight_and_limits():
    s = PickupCall()
    q, _ = run_tool(s, "quote", {"weight_kg": 2, "length_cm": 40, "width_cm": 30, "height_cm": 20, "to_pincode": "600001"})
    assert q["chargeable_kg"] == 5.0 and q["price"] == 440
    assert "freight" in run_tool(s, "quote", {"weight_kg": 31, "to_pincode": "600001"})[0]["error"]
    assert run_tool(s, "quote", {"weight_kg": 1, "to_pincode": "744101", "express": True})[1]
    assert run_tool(s, "quote", {"weight_kg": 1, "to_pincode": "791001"})[1]


def test_booking_needs_contents_check_yes_open_slot_and_bengaluru_pickup():
    s = PickupCall()
    assert run_tool(s, "book_pickup", BOOK)[1]                                      # contents not checked
    run_tool(s, "check_contents", {"contents": "books"})
    assert run_tool(s, "book_pickup", {**BOOK, "confirmed": False})[1]
    assert run_tool(s, "book_pickup", {**BOOK, "pickup_pincode": "600001"})[1]
    assert run_tool(s, "book_pickup", {**BOOK, "slot": "2026-12-29 09:00-10:00"})[1]
    r, err = run_tool(s, "book_pickup", BOOK)
    assert not err and r["price"] == 250 and "cash or UPI" in r["pay"]


def test_same_day_cutoff():
    s = PickupCall()
    s.now = s.now.replace(hour=13, minute=30)
    assert not any(x.startswith("2026-12-29") for x in run_tool(s, "pickup_slots", {})[0]["slots"])


def test_insurance_required_over_50k():
    s = PickupCall()
    run_tool(s, "check_contents", {"contents": "laptop", "declared_value": 80000})
    assert "insurance" in run_tool(s, "book_pickup", BOOK)[0]["error"]
    assert not run_tool(s, "book_pickup", {**BOOK, "insured": True})[1]


def test_only_sender_can_change_a_shipment():
    meena, arjun = PickupCall(), PickupCall(caller_id="9845067890")
    assert "sender" in run_tool(meena, "cancel_pickup", {"awb": "DX4410", "confirmed": True})[0]["error"]
    assert "sender" in run_tool(meena, "reschedule_pickup", {"awb": "DX4410", "slot": "2026-12-31 10:00-14:00"})[0]["error"]
    assert not run_tool(arjun, "cancel_pickup", {"awb": "DX4410", "confirmed": True})[1]
    assert run_tool(meena, "cancel_pickup", {"awb": "DX4401", "confirmed": True})[1]          # already in transit
