"""Refill line tools with the agency's rules enforced in code, whatever the model says.

- Identify the consumer from the caller ID (registered mobile) or the 7-digit consumer number, read back.
- A refill can be booked 15 days after the last delivery, and not while another booking is open.
- KYC must be complete to book. The 12-a-year subsidy quota decides whether the subsidy will be credited;
  the price on delivery is the same and is the only amount the delivery person may collect.
- Booked before 2 pm: delivered tomorrow; after: the day after. The caller picks subah or shaam.
- A gas leak always gets the safety steps and an emergency ticket first, before anything else.
- Address changes, transfers and new connections need documents at the agency: callback only.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "identify_consumer", "description": "Find the consumer by caller ID (no arguments) or by the 7-digit consumer number they read out.",
     "input_schema": _obj({"consumer_no": {"type": "string"}}, [])},
    {"name": "check_refill", "description": "Whether a refill can be booked now, the earliest delivery date, price and subsidy status.",
     "input_schema": _obj({}, [])},
    {"name": "book_refill", "description": "Book a refill. Read back the day, slot and price first; confirmed=true only after a clear yes.",
     "input_schema": _obj({"slot": {"type": "string", "enum": ["subah", "shaam"]}, "day": {"type": "string", "description": "YYYY-MM-DD, optional"},
                           "confirmed": {"type": "boolean"}}, ["slot", "confirmed"])},
    {"name": "booking_status", "description": "Status of the consumer's open booking.", "input_schema": _obj({}, [])},
    {"name": "cancel_booking", "description": "Cancel the open booking, only after the caller confirms.",
     "input_schema": _obj({"confirmed": {"type": "boolean"}}, ["confirmed"])},
    {"name": "report_leak", "description": "Gas leak or smell of gas. Call this first, before anything else, then give the safety steps it returns.",
     "input_schema": _obj({"detail": {"type": "string"}}, ["detail"])},
    {"name": "log_complaint", "description": "Complaint: delivery person asked for extra money, rude behaviour, damaged or underweight cylinder, late delivery.",
     "input_schema": _obj({"kind": {"type": "string", "enum": ["extra_money", "behaviour", "cylinder_condition", "late_delivery", "other"]},
                           "detail": {"type": "string"}}, ["kind", "detail"])},
    {"name": "request_agency_callback", "description": "Agency staff call back: address change, transfer, new connection, or the caller wants a person.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
]


class ToolError(Exception):
    pass


def _consumer(s) -> dict:
    if not s.consumer_no:
        raise ToolError("Identify the consumer first (identify_consumer).")
    return s.books["consumers"][s.consumer_no]


def identify_consumer(s, consumer_no: str | None = None) -> dict:
    cons = s.books["consumers"]
    if consumer_no:
        no = "".join(ch for ch in consumer_no if ch.isdigit())
        if no not in cons:
            raise ToolError(f"No consumer {no}. Ask them to read the 7-digit number on the gas card again.")
    else:
        no = next((k for k, c in cons.items() if c["mobile"] == s.caller_id), None)
        if not no:
            return {"found": False, "ask": "consumer_no"}
    s.consumer_no = no
    c = cons[no]
    return {"found": True, "consumer_no": no, "name": c["name"], "area": c["area"], "via": "consumer_no" if consumer_no else "caller_id"}


def _earliest(s) -> date:
    return (s.now + timedelta(days=1 if s.now.hour < s.books["cutoff_hour"] else 2)).date()


def check_refill(s) -> dict:
    c = _consumer(s)
    b = s.books
    out = {"price": b["cylinder"]["price"], "size": b["cylinder"]["size"], "slots": b["slots"]}
    if not c["kyc"]:
        return {**out, "can_book": False, "reason": "kyc_pending"}
    if c.get("open_booking") or any(x["consumer_no"] == s.consumer_no for x in b["bookings"]):
        return {**out, "can_book": False, "reason": "open_booking"}
    allowed_from = date.fromisoformat(c["last_delivery"]) + timedelta(days=b["min_gap_days"])
    if s.now.date() < allowed_from:
        return {**out, "can_book": False, "reason": "too_soon", "last_delivery": c["last_delivery"], "book_from": allowed_from.isoformat()}
    quota_left = b["subsidy"]["annual_quota"] - c["used_this_year"]
    return {**out, "can_book": True, "earliest": _earliest(s).isoformat(), "subsidy": quota_left > 0,
            "subsidy_amount": b["subsidy"]["amount"] if quota_left > 0 else 0, "quota_left": max(quota_left, 0)}


def book_refill(s, slot: str, confirmed: bool, day: str | None = None) -> dict:
    chk = check_refill(s)
    if not chk["can_book"]:
        raise ToolError(f"Can't book: {chk['reason']}.")
    if slot not in s.books["slots"]:
        raise ToolError("slot must be subah or shaam")
    d = date.fromisoformat(day) if day else date.fromisoformat(chk["earliest"])
    if d < date.fromisoformat(chk["earliest"]):
        raise ToolError(f"Earliest delivery is {chk['earliest']}.")
    if d.weekday() == 6:
        raise ToolError("No deliveries on Sunday; offer the next day.")
    if not confirmed:
        raise ToolError("Read back the day, slot and price, and get a clear yes first.")
    bk = {"id": f"BK-{77200 + len(s.books['bookings']) + 1}", "consumer_no": s.consumer_no, "day": d.isoformat(), "slot": slot,
          "price": chk["price"], "subsidy": chk["subsidy"], "status": "booked"}
    s.books["bookings"].append(bk)
    return {**bk, "slot_time": s.books["slots"][slot]}


def booking_status(s) -> dict:
    c = _consumer(s)
    mine = [x for x in s.books["bookings"] if x["consumer_no"] == s.consumer_no]
    ob = c.get("open_booking") or (mine[-1] if mine else None)
    if not ob:
        return {"open": False, "last_delivery": c["last_delivery"]}
    return {"open": True, **ob, "slot_time": s.books["slots"].get(ob.get("slot"), "")}


def cancel_booking(s, confirmed: bool) -> dict:
    c = _consumer(s)
    st = booking_status(s)
    if not st["open"]:
        raise ToolError("No open booking to cancel.")
    if st.get("status") == "out_for_delivery":
        raise ToolError("Already out for delivery; can't cancel. The caller can refuse it at the door.")
    if not confirmed:
        raise ToolError("Confirm with the caller first.")
    if c.get("open_booking"):
        c.pop("open_booking")
    for x in s.books["bookings"]:
        if x["consumer_no"] == s.consumer_no and x["status"] == "booked":
            x["status"] = "cancelled"
    return {"cancelled": st["id"]}


def report_leak(s, detail: str) -> dict:
    t = {"id": f"EM-{900 + len(s.books['tickets']) + 1}", "kind": "leak", "priority": "p0", "detail": detail[:200],
         "consumer_no": s.consumer_no, "response": "emergency mechanic within 1 hour"}
    s.books["tickets"].append(t)
    return {**t, "helpline": s.books["emergency_helpline"],
            "steps": ["turn off the regulator", "don't switch any lights or appliances on or off", "no flame or matches",
                      "open doors and windows", "go outside if the smell is strong"]}


def log_complaint(s, kind: str, detail: str) -> dict:
    t = {"id": f"CP-{4100 + len(s.books['tickets']) + 1}", "kind": kind, "priority": "high" if kind == "extra_money" else "normal",
         "detail": detail[:200], "consumer_no": s.consumer_no}
    s.books["tickets"].append(t)
    out = {**t, "within": "24 hours"}
    if kind == "extra_money":
        out["rule"] = f"Only the bill amount ({s.books['cylinder']['price']} rupees) is payable; no delivery charge or tip is due."
    return out


def request_agency_callback(s, reason: str) -> dict:
    cb = {"id": f"CB-{600 + len(s.books['callbacks']) + 1}", "reason": reason[:200], "consumer_no": s.consumer_no,
          "within": "4 working hours", "bring": "gas card and address proof" if "address" in reason.lower() or "transfer" in reason.lower() else None}
    s.books["callbacks"].append(cb)
    return cb


REGISTRY: dict[str, Callable[..., dict]] = {
    "identify_consumer": identify_consumer, "check_refill": check_refill, "book_refill": book_refill,
    "booking_status": booking_status, "cancel_booking": cancel_booking, "report_leak": report_leak,
    "log_complaint": log_complaint, "request_agency_callback": request_agency_callback}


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
