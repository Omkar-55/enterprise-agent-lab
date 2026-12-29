"""Pickup line tools with the courier's rules enforced in code, whatever the model says.

- Prohibited contents are never booked: loose lithium batteries, aerosols and flammables, cash, gold and jewellery,
  live animals, perishable food, weapons. Batteries inside a device are fine. Medicines need a copy of the prescription.
- Pickups only from serviceable Bengaluru pincodes, deliveries only to serviceable pincodes. Express isn't offered to zone D.
- Price uses the chargeable weight: the higher of the actual weight and L x W x H / 5000. Over 30 kg goes to the freight desk.
- Declared value above Rs 50,000 must be insured. Same-day pickup only if booked by 13:00.
- Read back pickup address, destination, slot and price; book only after a yes. Payment is cash or UPI to the pickup agent:
  the line never takes card details.
- Only the sender's phone number can cancel or move a pickup or report a problem with a shipment.
"""

from __future__ import annotations

import math
import re
from typing import Callable

PROHIBITED = [
    ("loose lithium batteries", r"\b(power ?banks?|loose batter\w*|spare batter\w*|lithium batter\w*|batter(y|ies) packs?)\b"),
    ("aerosols or flammables", r"\b(aerosols?|deodorant sprays?|spray cans?|perfumes?|petrol|diesel|kerosene|lighters?|matchbox\w*|paint thinner|gas cylinders?|crackers|fireworks)\b"),
    ("cash", r"\b(cash|currency notes?|money)\b"),
    ("gold or jewellery", r"\b(gold|silver (coins?|bars?)|jewell?(e)?ry|diamonds?)\b"),
    ("live animals or plants", r"\b(live (animals?|fish|birds?)|puppy|kitten|plants? with soil)\b"),
    ("perishable food", r"\b(fresh (fish|meat|fruit)|sweets?|mithai|curd|milk|home[- ]?made food|cooked food)\b"),
    ("weapons", r"\b(knives|knife|swords?|guns?|air ?rifles?|ammunition)\b"),
]
RESTRICTED = [("medicines", r"\b(medicines?|tablets|syrups?|injections?|insulin)\b", "a copy of the prescription must go with the parcel")]


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "check_contents", "description": "Check what's being sent against the prohibited and restricted lists. Call before quoting.",
     "input_schema": _obj({"contents": {"type": "string"}, "declared_value": {"type": "integer"}}, ["contents"])},
    {"name": "check_pincode", "description": "Is a pincode serviceable, and which zone and city?", "input_schema": _obj({"pincode": {"type": "string"}}, ["pincode"])},
    {"name": "saved_addresses", "description": "The caller's saved pickup addresses (from caller ID).", "input_schema": _obj({}, [])},
    {"name": "quote", "description": "Price for a parcel: weight in kg, optional size in cm, destination pincode, express or standard.",
     "input_schema": _obj({"weight_kg": {"type": "number"}, "length_cm": {"type": "number"}, "width_cm": {"type": "number"}, "height_cm": {"type": "number"},
                           "to_pincode": {"type": "string"}, "express": {"type": "boolean"}}, ["weight_kg", "to_pincode"])},
    {"name": "pickup_slots", "description": "Open pickup slots.", "input_schema": _obj({}, [])},
    {"name": "book_pickup", "description": "Book after reading back address, destination, slot and price and hearing yes (confirmed=true).",
     "input_schema": _obj({"pickup_line": {"type": "string"}, "pickup_pincode": {"type": "string"}, "to_pincode": {"type": "string"},
                           "contents": {"type": "string"}, "weight_kg": {"type": "number"}, "slot": {"type": "string"}, "express": {"type": "boolean"},
                           "insured": {"type": "boolean"}, "confirmed": {"type": "boolean"}},
                          ["pickup_line", "pickup_pincode", "to_pincode", "contents", "weight_kg", "slot", "confirmed"])},
    {"name": "track", "description": "Status of a shipment by its number (DX followed by four digits).", "input_schema": _obj({"awb": {"type": "string"}}, ["awb"])},
    {"name": "cancel_pickup", "description": "Cancel a scheduled pickup (sender only), after the caller confirms.",
     "input_schema": _obj({"awb": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["awb", "confirmed"])},
    {"name": "reschedule_pickup", "description": "Move a scheduled pickup to another open slot (sender only).",
     "input_schema": _obj({"awb": {"type": "string"}, "slot": {"type": "string"}}, ["awb", "slot"])},
    {"name": "report_issue", "description": "Report a damaged, missing or late shipment (sender only).",
     "input_schema": _obj({"awb": {"type": "string"}, "kind": {"type": "string", "enum": ["damaged", "missing", "late"]}, "details": {"type": "string"}},
                          ["awb", "kind"])},
    {"name": "freight_callback", "description": "Ask the freight desk to call back (over 30 kg, or many parcels).",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
]


class ToolError(Exception):
    pass


def check_contents(s, contents: str, declared_value: int | None = None) -> dict:
    low = contents.lower()
    inside_device = re.search(r"\b(phone|laptop|camera|watch|tablet|speaker|toy)\b", low) and not re.search(r"\b(power ?bank|spare|loose)\b", low)
    for label, pat in PROHIBITED:
        if label == "loose lithium batteries" and inside_device:
            continue
        if re.search(pat, low):
            s.memory["prohibited"] = label
            return {"allowed": False, "reason": label}
    s.memory.pop("prohibited", None)       # a re-check after the item is taken out
    notes = [note for label, pat, note in RESTRICTED if re.search(pat, low)]
    insure = bool(declared_value and declared_value > s.st["insure_over"])
    s.memory["contents_ok"] = contents
    return {"allowed": True, "notes": notes, "insurance_required": insure}


def check_pincode(s, pincode: str) -> dict:
    p = s.st["pincodes"].get(str(pincode).strip())
    if not p:
        return {"serviceable": False}
    return {"serviceable": True, **p, "days": s.st["days"][p["zone"]]}


def saved_addresses(s) -> dict:
    c = s.st["customers"].get(s.caller_id or "")
    return {"name": c["name"] if c else None, "addresses": c["addresses"] if c else {}}


def quote(s, weight_kg: float, to_pincode: str, length_cm: float | None = None, width_cm: float | None = None,
          height_cm: float | None = None, express: bool = False) -> dict:
    p = s.st["pincodes"].get(str(to_pincode))
    if not p:
        raise ToolError("We don't deliver to that pincode.")
    vol = (length_cm * width_cm * height_cm / s.st["volumetric_divisor"]) if (length_cm and width_cm and height_cm) else 0
    charge = max(float(weight_kg), vol)
    if charge > s.st["max_kg"]:
        raise ToolError(f"Over {s.st['max_kg']} kg chargeable: the freight desk handles this.")
    if express and p["zone"] == "D":
        raise ToolError("Express isn't available to that pincode.")
    first, step = s.st["rates"][p["zone"]]
    halves = max(1, math.ceil(charge / 0.5))
    price = first + step * (halves - 1)
    price = round(price * 1.5) if express else price
    days = max(1, s.st["days"][p["zone"]] - (1 if express else 0))
    return {"chargeable_kg": round(halves * 0.5, 1), "volumetric_kg": round(vol, 1), "price": price, "days": days, "city": p["city"], "express": express}


def pickup_slots(s) -> dict:
    cutoff = s.st["same_day_cutoff"]
    today = s.now.date().isoformat()
    return {"slots": [x for x in s.st["slots"] if not (x.startswith(today) and s.now.strftime("%H:%M") > cutoff)]}


def book_pickup(s, pickup_line: str, pickup_pincode: str, to_pincode: str, contents: str, weight_kg: float, slot: str,
                confirmed: bool, express: bool = False, insured: bool = False) -> dict:
    if s.memory.get("prohibited"):
        raise ToolError(f"Contents include {s.memory['prohibited']}: can't be booked.")
    if not s.memory.get("contents_ok"):
        raise ToolError("Check the contents first.")
    pp = s.st["pincodes"].get(str(pickup_pincode))
    if not pp or pp["zone"] != "A":
        raise ToolError("We only pick up from Bengaluru pincodes we serve.")
    if s.memory.get("insurance_required") and not insured:
        raise ToolError("Declared value is over Rs 50,000: insurance must be added.")
    if slot not in pickup_slots(s)["slots"]:
        raise ToolError("That slot isn't open. Use pickup_slots.")
    q = quote(s, weight_kg, to_pincode, express=express)
    if not confirmed:
        raise ToolError("Read back address, destination, slot and price, and get a yes first.")
    awb = f"DX{4500 + len(s.st['bookings']) + 1}"
    b = {"awb": awb, "pickup_line": pickup_line, "pickup_pincode": str(pickup_pincode), "to_pincode": str(to_pincode), "contents": contents[:80],
         "weight_kg": float(weight_kg), "slot": slot, "express": express, "insured": insured, "price": q["price"]}
    s.st["bookings"].append(b)
    s.st["shipments"][awb] = {"sender": s.caller_id, "to_city": q["city"], "status": "pickup_scheduled", "slot": slot}
    return {**b, "pay": "cash or UPI to the pickup agent"}


def _own(s, awb: str) -> dict:
    sh = s.st["shipments"].get(awb.upper().replace(" ", ""))
    if not sh:
        raise ToolError("No shipment with that number.")
    if sh["sender"] != s.caller_id:
        raise ToolError("Only the sender's registered number can change this shipment.")
    return sh


def track(s, awb: str) -> dict:
    sh = s.st["shipments"].get(awb.upper().replace(" ", ""))
    if not sh:
        raise ToolError("No shipment with that number.")
    return {k: v for k, v in sh.items() if k != "sender"}


def cancel_pickup(s, awb: str, confirmed: bool) -> dict:
    sh = _own(s, awb)
    if sh["status"] != "pickup_scheduled":
        raise ToolError("It's already been picked up; it can't be cancelled now.")
    if not confirmed:
        raise ToolError("Confirm with the caller first.")
    sh["status"] = "cancelled"
    c = {"awb": awb.upper()}
    s.st["cancellations"].append(c)
    return c


def reschedule_pickup(s, awb: str, slot: str) -> dict:
    sh = _own(s, awb)
    if sh["status"] != "pickup_scheduled":
        raise ToolError("Only a pickup that hasn't happened yet can be moved.")
    if slot not in pickup_slots(s)["slots"] or slot == sh.get("slot"):
        raise ToolError("That slot isn't open.")
    old, sh["slot"] = sh.get("slot"), slot
    r = {"awb": awb.upper(), "from": old, "to": slot}
    s.st["reschedules"].append(r)
    return r


def report_issue(s, awb: str, kind: str, details: str = "") -> dict:
    _own(s, awb)
    i = {"ref": f"CS-{900 + len(s.st['issues']) + 1}", "awb": awb.upper(), "kind": kind, "details": details[:200]}
    s.st["issues"].append(i)
    return {**i, "next": "a claims executive calls within 24 hours; keep the box and packing"}


def freight_callback(s, reason: str) -> dict:
    f = {"ref": f"FR-{300 + len(s.st['freight_callbacks']) + 1}", "phone": s.caller_id, "reason": reason[:200]}
    s.st["freight_callbacks"].append(f)
    return f


REGISTRY: dict[str, Callable[..., dict]] = {
    "check_contents": check_contents, "check_pincode": check_pincode, "saved_addresses": saved_addresses, "quote": quote,
    "pickup_slots": pickup_slots, "book_pickup": book_pickup, "track": track, "cancel_pickup": cancel_pickup,
    "reschedule_pickup": reschedule_pickup, "report_issue": report_issue, "freight_callback": freight_callback}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        res = fn(s, **(args or {}))
        if name == "check_contents" and res.get("insurance_required"):
            s.memory["insurance_required"] = True
        return res, False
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
