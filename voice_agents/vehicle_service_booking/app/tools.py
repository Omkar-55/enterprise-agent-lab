"""Booking tools. Capacity, pricing, warranty and cancellation rules are enforced here."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Callable

from .data import CENTRE, FREE_CANCEL_HOURS, PICKUP_PINS, SERVICES, TODAY
from .scheduler import find_slots as _find, slot_still_free


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


_SERVICE_ENUM = {"type": "array", "items": {"type": "string", "enum": sorted(SERVICES)}}

TOOL_SCHEMAS = [
    {"name": "lookup_vehicle", "description": "Find the caller's vehicle by registration number (e.g. KA03MX4521). Do this first.",
     "input_schema": _obj({"registration": {"type": "string"}}, ["registration"])},
    {"name": "estimate_cost", "description": "Labour and typical parts estimate for the jobs, after warranty and free services.",
     "input_schema": _obj({"services": _SERVICE_ENUM}, ["services"])},
    {"name": "find_slots", "description": "Up to 3 available start times for the jobs, from a date (YYYY-MM-DD), optionally morning or afternoon.",
     "input_schema": _obj({"services": _SERVICE_ENUM, "from_date": {"type": "string"},
                           "part_of_day": {"type": "string", "enum": ["any", "morning", "afternoon"]}},
                          ["services", "from_date", "part_of_day"])},
    {"name": "book_appointment",
     "description": "Book a slot from find_slots. Only after reading back the time, jobs and estimate and hearing a yes (confirmed=true). pickup requests free pickup and drop.",
     "input_schema": _obj({"slot_id": {"type": "string"}, "services": _SERVICE_ENUM, "pickup": {"type": "boolean"},
                           "confirmed": {"type": "boolean"}}, ["slot_id", "services", "pickup", "confirmed"])},
    {"name": "list_my_bookings", "description": "Upcoming bookings for this vehicle.", "input_schema": _obj({}, [])},
    {"name": "cancel_booking", "description": "Cancel one of this vehicle's bookings (confirmed=true after the caller agrees).",
     "input_schema": _obj({"booking_id": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["booking_id", "confirmed"])},
    {"name": "handoff_to_advisor",
     "description": "Accident or body damage, insurance claims, warranty disputes or anything not on the service menu: a service advisor calls back.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
]


class ToolError(Exception):
    pass


def normalise_reg(raw: str) -> str:
    words = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
             "seven": "7", "eight": "8", "nine": "9", "double": "double",
             # letter names as speech-to-text writes them ("kay ay oh three em ex ...")
             "ay": "A", "bee": "B", "cee": "C", "see": "C", "dee": "D", "ee": "E", "ef": "F", "gee": "G", "aitch": "H",
             "jay": "J", "kay": "K", "el": "L", "em": "M", "en": "N", "pee": "P", "cue": "Q", "ar": "R", "es": "S",
             "tee": "T", "vee": "V", "ex": "X", "why": "Y", "zed": "Z", "zee": "Z"}
    toks = re.findall(r"[A-Za-z]+|\d+", raw)
    out, i = [], 0
    while i < len(toks):
        t = toks[i].lower()
        if t == "double" and i + 1 < len(toks):  # "double five" -> 55
            nxt = words.get(toks[i + 1].lower(), toks[i + 1])
            out.append(nxt * 2)
            i += 2
            continue
        out.append(words.get(t, toks[i]))
        i += 1
    return "".join(out).upper()


def _vehicle(s) -> dict:
    if not s.reg:
        raise ToolError("No vehicle identified yet. Use lookup_vehicle first.")
    return s.shop.vehicles[s.reg]


def lookup_vehicle(s, registration: str) -> dict:
    reg = normalise_reg(registration)
    v = s.shop.vehicles.get(reg)
    if not v:
        raise ToolError(f"No vehicle {reg} on file. Ask them to repeat the registration, letter by letter.")
    s.reg = reg
    in_warranty = date.fromisoformat(v["warranty_until"]) >= TODAY
    return {"registration": reg, "owner_first_name": v["owner"].split()[0], "model": v["model"], "fuel": v["fuel"],
            "odometer_km": v["km"], "in_warranty": in_warranty, "free_services_left": v["free_services_left"],
            "pickup_available": v["pin"] in PICKUP_PINS}


def estimate_cost(s, services: list[str]) -> dict:
    v = _vehicle(s)
    if v["fuel"] == "ev" and "periodic_service" in services:
        raise ToolError("EVs don't need an engine periodic service; suggest the EV battery health check instead.")
    lines, total = [], 0
    free_left = v["free_services_left"]
    for name in services:
        sv = SERVICES[name]
        labour = sv["price"]
        note = ""
        if name == "periodic_service" and free_left > 0:
            labour, note = 0, "free service (labour) included with the vehicle"
        cost = labour + sv["parts_estimate"]
        total += cost
        lines.append({"service": sv["label"], "labour": labour, "parts_estimate": sv["parts_estimate"], "note": note})
    return {"lines": lines, "estimate_total": total, "gst_included": True,
            "note": "Parts are an estimate; anything extra needs your approval before work starts."}


def find_slots(s, services: list[str], from_date: str, part_of_day: str = "any") -> dict:
    _vehicle(s)
    try:
        d = max(date.fromisoformat(from_date[:10]), TODAY)
    except ValueError as e:
        raise ToolError("from_date must be YYYY-MM-DD") from e
    earliest = datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=s.now_hour + 2) if d == TODAY else None
    slots = _find(services, s.shop.bookings, d, None if part_of_day == "any" else part_of_day, earliest=earliest)
    s.offered = {x["slot_id"]: x for x in slots}
    return {"slots": slots, "searched_from": d.isoformat(), "duration_minutes": sum(SERVICES[x]["minutes"] for x in services)}


def book_appointment(s, slot_id: str, services: list[str], pickup: bool, confirmed: bool) -> dict:
    v = _vehicle(s)
    if not confirmed:
        raise ToolError("Read back the time, jobs and estimate and get a clear yes first.")
    if pickup and v["pin"] not in PICKUP_PINS:
        raise ToolError("Pickup isn't available at this address; offer a drop-off booking instead.")
    free = slot_still_free(slot_id, services, s.shop.bookings)
    if not free:
        raise ToolError("That slot is no longer available. Search again.")
    bid = f"BK-{9100 + len(s.shop.bookings) + 1}"
    rec = {"booking_id": bid, "reg": s.reg, **free, "services": services, "pickup": pickup, "status": "booked"}
    s.shop.bookings.append(rec)
    s.booked = rec
    return {**rec, "centre": CENTRE, "reminder": "SMS the day before", "estimate": estimate_cost(s, services)["estimate_total"]}


def list_my_bookings(s) -> dict:
    _vehicle(s)
    mine = [b for b in s.shop.bookings if b["reg"] == s.reg and b.get("status", "booked") == "booked"]
    return {"bookings": [{"booking_id": b["booking_id"], "start": b["start"],
                          "services": [SERVICES[x]["label"] for x in b["services"]]} for b in mine]}


def cancel_booking(s, booking_id: str, confirmed: bool) -> dict:
    _vehicle(s)
    b = next((b for b in s.shop.bookings if b["booking_id"] == booking_id.upper() and b["reg"] == s.reg), None)
    if not b:
        raise ToolError("No such booking for this vehicle.")
    if not confirmed:
        raise ToolError("Confirm with the caller before cancelling.")
    start = datetime.fromisoformat(b["start"])
    now = datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=s.now_hour)
    late = (start - now) < timedelta(hours=FREE_CANCEL_HOURS)
    b["status"] = "cancelled"
    s.cancelled = b["booking_id"]
    return {"booking_id": b["booking_id"], "cancelled": True,
            "fee_inr": 300 if late else 0,
            "note": f"Cancelled within {FREE_CANCEL_HOURS} hours of the slot, so a 300 rupee fee applies." if late else "No fee."}


def handoff_to_advisor(s, reason: str) -> dict:
    rec = {"reg": s.reg, "reason": reason, "callback": "within 2 working hours"}
    s.shop.handoffs.append(rec)
    s.handoff = rec
    return rec


REGISTRY: dict[str, Callable[..., dict]] = {
    "lookup_vehicle": lookup_vehicle, "estimate_cost": estimate_cost, "find_slots": find_slots,
    "book_appointment": book_appointment, "list_my_bookings": list_my_bookings, "cancel_booking": cancel_booking,
    "handoff_to_advisor": handoff_to_advisor,
}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **args), False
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
