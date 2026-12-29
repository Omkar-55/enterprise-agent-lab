"""Clinic rules held in the tool layer, whatever the brain says."""

from app.session import ClinicCall
from app.tools import run_tool


def call(**kw):
    return ClinicCall(**kw)


def test_red_flag_blocks_booking():
    s = call()
    run_tool(s, "find_patient", {"name": "Ravi Kumar", "birth_year": 1984})
    r, _ = run_tool(s, "triage", {"reason": "he has chest pain and is sweating"})
    assert r["level"] == "emergency"
    _, err = run_tool(s, "find_slots", {"reason": "check-up", "from_date": "2026-12-29"})
    assert err
    _, err = run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "11:30", "confirmed": True})
    assert err and s.st["bookings"] == []


def test_other_family_number_cannot_see_patient():
    s = call(caller_id="9900033055")
    _, err = run_tool(s, "find_patient", {"name": "Ravi Kumar", "birth_year": 1984})
    assert err and s.patient_id is None
    _, err = run_tool(s, "list_appointments", {})
    assert err


def test_child_goes_to_childrens_doctor_and_skin_to_dermatologist():
    s = call()
    run_tool(s, "find_patient", {"name": "Aarav", "birth_year": 2019})
    assert run_tool(s, "find_slots", {"reason": "rash", "from_date": "2026-12-29"})[0]["doctor"] == "dr_khan"
    run_tool(s, "find_patient", {"name": "Lakshmi", "birth_year": 1987})
    assert run_tool(s, "find_slots", {"reason": "itchy rash", "from_date": "2026-12-29"})[0]["doctor"] == "dr_rao"


def test_reserved_slot_only_for_urgent():
    s = call()
    run_tool(s, "find_patient", {"name": "Ravi", "birth_year": 1984})
    run_tool(s, "triage", {"reason": "check-up"})
    _, err = run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "12:45", "confirmed": True})
    assert err
    run_tool(s, "triage", {"reason": "fever for 4 days"})
    r, err = run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "12:45", "confirmed": True})
    assert not err and r["urgent"]


def test_booking_needs_a_yes_and_an_open_slot():
    s = call()
    run_tool(s, "find_patient", {"name": "Ravi", "birth_year": 1984})
    assert run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "16:00", "confirmed": False})[1]
    assert run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "15:00", "confirmed": True})[1]
    assert not run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "16:00", "confirmed": True})[1]
    assert run_tool(s, "book", {"doctor": "dr_iyer", "date": "2026-12-29", "time": "16:00", "confirmed": True})[1]   # gone now


def test_past_slots_today_are_not_offered():
    s = call()
    run_tool(s, "find_patient", {"name": "Fatima", "birth_year": 1959})
    s.caller_id = "9900033011"
    s2 = call()
    run_tool(s2, "find_patient", {"name": "Ravi", "birth_year": 1984})
    s2.now = s2.now.replace(hour=12)
    times = [x["time"] for x in run_tool(s2, "find_slots", {"reason": "check-up", "from_date": "2026-12-29"})[0]["slots"] if x["date"] == "2026-12-29"]
    assert "11:30" not in times and "16:00" in times
