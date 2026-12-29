from datetime import date

from app.data import BAYS, TECHS, Shop
from app.scheduler import find_slots, requirements, slot_still_free
from app.session import BookingCall
from app.tools import normalise_reg, run_tool


def test_requirements_pick_most_specialised_bay_and_all_skills():
    r = requirements(["brake_inspection", "wheel_alignment"])
    assert r["bay"] == "alignment" and r["skills"] == {"general", "alignment"} and r["minutes"] == 120


def test_slots_respect_bay_type_and_skills():
    for slot in find_slots(["ev_battery_check"], Shop().bookings, date(2026, 12, 30)):
        assert BAYS[slot["bay"]] == "ev" and "ev" in TECHS[slot["tech"]]["skills"]
    for slot in find_slots(["ac_service"], Shop().bookings, date(2026, 12, 30)):
        assert "ac" in TECHS[slot["tech"]]["skills"]


def test_closed_days_and_full_mornings_are_skipped():
    slots = find_slots(["periodic_service"], Shop().bookings, date(2027, 1, 1), part="morning")
    days = {s["start"][:10] for s in slots}
    assert "2027-01-01" not in days and "2027-01-02" not in days and "2027-01-03" not in days  # holiday, full, Sunday


def test_slot_rechecked_at_booking_time():
    shop = Shop()
    slot = find_slots(["periodic_service"], shop.bookings, date(2026, 12, 30))[0]
    assert slot_still_free(slot["slot_id"], ["periodic_service"], shop.bookings)
    shop.bookings.append({"booking_id": "X", "reg": "X", "bay": slot["bay"], "tech": "T9", "start": slot["start"], "end": slot["end"]})
    assert slot_still_free(slot["slot_id"], ["periodic_service"], shop.bookings) is None


def test_spoken_registration():
    assert normalise_reg("K A zero three M X four five two one") == "KA03MX4521"
    assert normalise_reg("KA 51 EV double zero eight eight") == "KA51EV0088"


def booked_call(reg="KA03MX4521"):
    s = BookingCall()
    run_tool(s, "lookup_vehicle", {"registration": reg})
    return s


def test_free_service_and_ev_rules():
    s = booked_call()
    est, _ = run_tool(s, "estimate_cost", {"services": ["periodic_service"]})
    assert est["estimate_total"] == 2800  # labour free, parts estimate only
    ev = booked_call("KA51EV0088")
    assert run_tool(ev, "estimate_cost", {"services": ["periodic_service"]})[1]


def test_booking_needs_confirmation_and_pickup_zone():
    s = booked_call("KA01AB7744")
    slot = run_tool(s, "find_slots", {"services": ["brake_inspection"], "from_date": "2026-12-30", "part_of_day": "any"})[0]["slots"][0]
    assert run_tool(s, "book_appointment", {"slot_id": slot["slot_id"], "services": ["brake_inspection"], "pickup": False, "confirmed": False})[1]
    res, err = run_tool(s, "book_appointment", {"slot_id": slot["slot_id"], "services": ["brake_inspection"], "pickup": True, "confirmed": True})
    assert err and "Pickup" in res["error"]


def test_late_cancellation_fee():
    s = booked_call()
    s.shop.bookings.append({"booking_id": "BK-7777", "reg": "KA03MX4521", "bay": "G2", "tech": "T4",
                            "start": "2026-12-29T13:00", "end": "2026-12-29T15:30", "services": ["periodic_service"]})
    res, _ = run_tool(s, "cancel_booking", {"booking_id": "BK-7777", "confirmed": True})
    assert res["fee_inr"] == 300
    res, _ = run_tool(s, "cancel_booking", {"booking_id": "BK-9004", "confirmed": True})
    assert res["fee_inr"] == 0


def test_cannot_cancel_someone_elses_booking():
    s = booked_call()
    assert run_tool(s, "cancel_booking", {"booking_id": "BK-9001", "confirmed": True})[1]
