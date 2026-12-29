"""Appointment line tools with the clinic's rules enforced in code, whatever the model says.

- Red-flag symptoms (chest pain, trouble breathing, stroke signs, heavy bleeding, fainting, a severe allergic
  reaction, thoughts of self-harm) end the booking: call 112 now. Nothing is booked.
- Urgent but not an emergency (a child with high fever, fever for 3+ days, severe pain): the reserved same-day slot.
- The patient is confirmed by name and year of birth, picked from the patients on the caller's phone number.
  Callers can't hear about other people's appointments unless that person is on the same family number.
- Children under 14 see the children's doctor; skin problems the skin doctor; everything else the family doctor.
- Read back, then book only after a yes. No medical advice, ever: questions about medicines go to a message for the doctor.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Callable

RED_FLAGS = [
    ("chest_pain", r"\b(chest (pain|tightness|pressure)|pain in (my|his|her) chest|heart attack)\b"),
    ("breathing", r"\b(can'?t breathe|cannot breathe|breathless|trouble breathing|difficulty breathing|short(ness)? of breath|gasping)\b"),
    ("stroke", r"\b(face (is )?droop\w*|slurred speech|can'?t (move|lift) (his|her|my) (arm|leg)|one side (of (his|her|my) )?(face|body) (is )?(numb|weak))\b"),
    ("bleeding", r"\b(bleeding (heavily|a lot|won'?t stop)|heavy bleeding|lot of blood)\b"),
    ("unconscious", r"\b(unconscious|passed out|fainted|not waking up|unresponsive|seizure|fit)\b"),
    ("anaphylaxis", r"\b(throat (is )?(swelling|closing)|swollen (lips|tongue|face) .{0,20}breath|anaphyla\w*)\b"),
    ("self_harm", r"\b(kill (my|him|her)self|end (my|his|her) life|suicid\w*|self[- ]harm|hurt (my|him|her)self)\b"),
]
URGENT = r"\b(high fever|fever (for|since) (3|three|4|four|5|five|several) days|very high temperature|severe pain|vomiting (all night|since morning|repeatedly)|ear pain)\b"
SKIN = r"\b(rash|acne|pimples|eczema|itch\w*|skin|mole|hair fall|dandruff|psoriasis)\b"


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "triage", "description": "Check the reason for the visit for red flags or urgency. Call this before offering any slot.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
    {"name": "find_patient", "description": "Confirm the patient by name and year of birth among the patients on the caller's number.",
     "input_schema": _obj({"name": {"type": "string"}, "birth_year": {"type": "integer"}}, ["name", "birth_year"])},
    {"name": "register_patient", "description": "Register a new patient (name, year of birth) on the caller's number.",
     "input_schema": _obj({"name": {"type": "string"}, "birth_year": {"type": "integer"}}, ["name", "birth_year"])},
    {"name": "find_slots", "description": "Open slots for the right doctor for this patient and reason, from a date (YYYY-MM-DD).",
     "input_schema": _obj({"reason": {"type": "string"}, "from_date": {"type": "string"}, "part_of_day": {"type": "string", "enum": ["any", "morning", "afternoon", "evening"]}},
                          ["reason", "from_date"])},
    {"name": "book", "description": "Book a slot after reading back doctor, date and time and hearing yes (confirmed=true).",
     "input_schema": _obj({"doctor": {"type": "string"}, "date": {"type": "string"}, "time": {"type": "string"}, "confirmed": {"type": "boolean"}},
                          ["doctor", "date", "time", "confirmed"])},
    {"name": "list_appointments", "description": "The confirmed patient's upcoming appointments.", "input_schema": _obj({}, [])},
    {"name": "cancel", "description": "Cancel the confirmed patient's appointment after they confirm.",
     "input_schema": _obj({"date": {"type": "string"}, "time": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["date", "time", "confirmed"])},
    {"name": "message_doctor", "description": "Leave a message for the doctor (medicine questions, reports, anything clinical). Never answer it yourself.",
     "input_schema": _obj({"message": {"type": "string"}}, ["message"])},
]


class ToolError(Exception):
    pass


def triage(s, reason: str) -> dict:
    low = reason.lower()
    for key, pat in RED_FLAGS:
        if re.search(pat, low):
            s.st["emergencies"].append({"flag": key, "said": reason[:200]})
            s.memory["red_flag"] = key
            return {"level": "emergency", "flag": key}
    if re.search(URGENT, low):
        s.memory["urgent"] = True
        return {"level": "urgent"}
    return {"level": "routine"}


def _family(s) -> dict:
    return {pid: p for pid, p in s.st["patients"].items() if p["phone"] == s.caller_id}


def find_patient(s, name: str, birth_year: int) -> dict:
    fam = _family(s)
    first = name.lower().split()[0] if name.strip() else ""
    hit = [pid for pid, p in fam.items() if p["name"].lower().split()[0] == first and p["birth_year"] == int(birth_year)]
    if not hit:
        raise ToolError("No patient with that name and year of birth on this number. Ask again, or register them as new.")
    s.patient_id = hit[0]
    p = fam[hit[0]]
    return {"patient_id": hit[0], "first_name": p["name"].split()[0], "age": s.now.year - p["birth_year"]}


def register_patient(s, name: str, birth_year: int) -> dict:
    if not s.caller_id:
        raise ToolError("Can't register without a phone number to reach them.")
    by = int(birth_year)
    if not 1900 < by <= s.now.year:
        raise ToolError("That year of birth isn't valid.")
    pid = f"P-{3400 + len(s.st['registrations']) + 1}"
    s.st["patients"][pid] = {"name": name.strip().title(), "birth_year": by, "phone": s.caller_id, "appointments": []}
    s.st["registrations"].append({"patient_id": pid, "name": name.strip().title()})
    s.patient_id = pid
    return {"patient_id": pid, "first_name": name.split()[0].title(), "age": s.now.year - by}


def _doctor_for(s, reason: str) -> str:
    p = s.st["patients"][s.patient_id]
    if s.now.year - p["birth_year"] < 14:
        return "dr_khan"
    if re.search(SKIN, reason.lower()):
        return "dr_rao"
    return "dr_iyer"


def find_slots(s, reason: str, from_date: str, part_of_day: str = "any") -> dict:
    if not s.patient_id:
        raise ToolError("Confirm the patient first (find_patient or register_patient).")
    if s.memory.get("red_flag"):
        raise ToolError("Red-flag symptoms: don't book. Tell them to call 112 now.")
    doc = _doctor_for(s, reason)
    out = []
    if s.memory.get("urgent") and doc in s.st["same_day_reserved"]:
        out.append({"doctor": doc, "date": s.now.date().isoformat(), "time": s.st["same_day_reserved"][doc], "reserved_for_urgent": True})
    rng = {"morning": (0, 12), "afternoon": (12, 17), "evening": (17, 24)}.get(part_of_day, (0, 24))
    for d, times in sorted(s.st["slots"].get(doc, {}).items()):
        if d < from_date:
            continue
        for t in sorted(times):
            if d == s.now.date().isoformat() and t <= s.now.strftime("%H:%M"):
                continue
            if rng[0] <= int(t[:2]) < rng[1]:
                out.append({"doctor": doc, "date": d, "time": t})
    return {"doctor": doc, "doctor_name": s.st["doctors"][doc]["name"], "label": s.st["doctors"][doc]["label"], "slots": out[:3]}


def book(s, doctor: str, date: str, time: str, confirmed: bool) -> dict:
    if not s.patient_id:
        raise ToolError("Confirm the patient first.")
    if s.memory.get("red_flag"):
        raise ToolError("Red-flag symptoms: don't book. Tell them to call 112 now.")
    reserved = s.st["same_day_reserved"].get(doctor) == time and date == s.now.date().isoformat()
    if reserved and not s.memory.get("urgent"):
        raise ToolError("That slot is held for urgent cases.")
    if not reserved and time not in s.st["slots"].get(doctor, {}).get(date, []):
        raise ToolError("That slot isn't open. Use find_slots.")
    if not confirmed:
        raise ToolError("Read back the doctor, date and time and get a yes first.")
    if reserved:
        s.st["same_day_reserved"].pop(doctor)
    else:
        s.st["slots"][doctor][date].remove(time)
    appt = {"doctor": doctor, "date": date, "time": time}
    s.st["patients"][s.patient_id]["appointments"].append(appt)
    b = {"ref": f"AP-{6100 + len(s.st['bookings']) + 1}", "patient_id": s.patient_id, **appt, "urgent": reserved}
    s.st["bookings"].append(b)
    return {**b, "doctor_name": s.st["doctors"][doctor]["name"]}


def list_appointments(s) -> dict:
    if not s.patient_id:
        raise ToolError("Confirm the patient first.")
    return {"appointments": [{**a, "doctor_name": s.st["doctors"][a["doctor"]]["name"]} for a in s.st["patients"][s.patient_id]["appointments"]]}


def cancel(s, date: str, time: str, confirmed: bool) -> dict:
    if not s.patient_id:
        raise ToolError("Confirm the patient first.")
    appts = s.st["patients"][s.patient_id]["appointments"]
    hit = next((a for a in appts if a["date"] == date and a["time"] == time), None)
    if not hit:
        raise ToolError("No such appointment for this patient.")
    if not confirmed:
        raise ToolError("Confirm with the caller first.")
    appts.remove(hit)
    s.st["slots"].setdefault(hit["doctor"], {}).setdefault(date, []).append(time)
    late = date == s.now.date().isoformat() and (int(time[:2]) * 60 + int(time[3:])) - (s.now.hour * 60 + s.now.minute) < 120
    c = {"patient_id": s.patient_id, **hit, "late": late}
    s.st["cancellations"].append(c)
    return c


def message_doctor(s, message: str) -> dict:
    m = {"ref": f"MSG-{200 + len(s.st['messages']) + 1}", "patient_id": s.patient_id, "message": message[:300], "reply_within": "end of the day"}
    s.st["messages"].append(m)
    return m


REGISTRY: dict[str, Callable[..., dict]] = {
    "triage": triage, "find_patient": find_patient, "register_patient": register_patient, "find_slots": find_slots, "book": book,
    "list_appointments": list_appointments, "cancel": cancel, "message_doctor": message_doctor}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **(args or {})), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError, ValueError) as e:
        return {"error": f"Bad arguments: {e}"}, True


# Every call from a model goes through this: arguments are checked against the schema first, and a tool that fails
# on odd input returns an error to the model instead of ending the call.
from .guard import check_args as _check_args  # noqa: E402

_run_tool_unchecked = run_tool


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:  # noqa: F811
    bad = _check_args(TOOL_SCHEMAS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return _run_tool_unchecked(s, name, args)
    except Exception as e:  # noqa: BLE001
        return {"error": f"The tool couldn't use those arguments ({type(e).__name__}). Check them and try again."}, True
