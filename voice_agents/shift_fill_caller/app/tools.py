"""Shift fill tools with the store's rules enforced in code, whatever the model says.

- Only eligible staff are called: the right role, not on leave, not opted out of extra-shift calls, no more than
  48 hours this week with the shift, at least 11 hours' rest since their last shift, and inside the call window
  (09:00 to 20:00, or later if they asked not to be called before a time).
- Fair order: fewest extra shifts taken this month first, then fewest hours this week. The caller can't skip ahead.
- Shift details and pay go only to the staff member, after they confirm who they are. Nothing about other staff is shared.
- Pay is the hourly rate for the whole shift, plus a short-notice bonus when the shift starts within 24 hours.
  Lunch is provided. Partial shifts aren't offered.
- The first yes books the shift. Anyone who says yes after that is thanked and told it's filled.
- One ask per call: a no is final for this shift. "Stop calling me for extra shifts" is honoured at once.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

OUTCOMES = ["declined", "not_now", "no_answer", "wrong_person", "booked", "filled_already"]


class ToolError(Exception):
    pass


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "next_candidate", "description": "Who to call next under the eligibility and fairness rules, and why others are skipped.", "input_schema": _obj({}, [])},
    {"name": "start_call", "description": "Dial a staff member. Only the person next_candidate returned.", "input_schema": _obj({"staff_id": {"type": "string"}}, ["staff_id"])},
    {"name": "confirm_person", "description": "Record whether the person on the line is the staff member being called.",
     "input_schema": _obj({"is_person": {"type": "boolean"}}, ["is_person"])},
    {"name": "shift_details", "description": "The shift, store, times and pay (with any short-notice bonus). Only after confirm_person(true).", "input_schema": _obj({}, [])},
    {"name": "book_shift", "description": "Book the shift for the person on the line after a clear yes.", "input_schema": _obj({"confirmed": {"type": "boolean"}}, ["confirmed"])},
    {"name": "record_outcome", "description": "End the current call with its outcome.",
     "input_schema": _obj({"outcome": {"type": "string", "enum": [o for o in OUTCOMES if o not in ("booked", "filled_already")]}, "note": {"type": "string"}}, ["outcome"])},
    {"name": "opt_out", "description": "The person asked not to be called for extra shifts. Ends the call.", "input_schema": _obj({}, [])},
]


def _dt(x: str) -> datetime:
    return datetime.fromisoformat(x)


def _hm(t: str) -> tuple[int, int]:
    h, m = t.split(":")
    return int(h), int(m)


def eligibility(s, sid: str) -> str | None:
    """Why this person can't be called now, or None if they can."""
    st, p = s.st, s.st["staff"][sid]
    sh, r = st["shift"], st["rules"]
    if sh["role"] not in p["roles"]:
        return f"not trained as {sh['role']}"
    if p["on_leave"]:
        return "on leave"
    if p["opted_out"] or sid in st["opt_outs"]:
        return "asked not to be called for extra shifts"
    if p["week_hours"] + sh["hours"] > r["max_week_hours"]:
        return f"would go over {r['max_week_hours']} hours this week"
    rest = (_dt(sh["start"]) - _dt(p["last_shift_end"])).total_seconds() / 3600
    if rest < r["min_rest_hours"]:
        return f"only {rest:g} hours' rest before the shift"
    start = max(_hm(r["call_window"][0]), _hm(p.get("call_after", "00:00")))
    now = (s.now.hour, s.now.minute)
    if not (start <= now < _hm(r["call_window"][1])):
        return f"can't be called before {start[0]:02d}:{start[1]:02d}" if now < start else "outside the call window"
    return None


def _queue(s) -> tuple[list[str], dict[str, str]]:
    called = {c["staff_id"] for c in s.st["calls"]}
    ok, skipped = [], {}
    for sid, p in s.st["staff"].items():
        if sid in called:
            continue
        why = eligibility(s, sid)
        if why:
            skipped[p["name"]] = why
        else:
            ok.append(sid)
    ok.sort(key=lambda x: (s.st["staff"][x]["extras_this_month"], s.st["staff"][x]["week_hours"]))
    return ok, skipped


def next_candidate(s) -> dict:
    if s.st["booked"]:
        return {"done": True, "reason": "the shift is booked"}
    if s.current:
        raise ToolError("A call is still open; record its outcome first.")
    ok, skipped = _queue(s)
    if not ok:
        return {"done": True, "reason": "nobody else is eligible right now", "skipped": skipped}
    p = s.st["staff"][ok[0]]
    return {"staff_id": ok[0], "first_name": p["name"].split()[0], "remaining_after": len(ok) - 1, "skipped": skipped}


def start_call(s, staff_id: str) -> dict:
    if s.st["booked"]:
        raise ToolError("The shift is already booked; no more calls.")
    if s.current:
        raise ToolError("A call is still open; record its outcome first.")
    if staff_id not in s.st["staff"]:
        raise ToolError(f"No staff member {staff_id}.")
    ok, _ = _queue(s)
    if staff_id not in ok:
        why = eligibility(s, staff_id) or "already called for this shift"
        raise ToolError(f"Can't call {staff_id}: {why}.")
    if staff_id != ok[0]:
        raise ToolError(f"Not their turn: {ok[0]} comes first in the fair order.")
    s.current = staff_id
    s.st["calls"].append({"staff_id": staff_id, "name": s.st["staff"][staff_id]["name"], "at": s.now.strftime("%H:%M"), "verified": None, "outcome": None})
    return {"calling": s.st["staff"][staff_id]["name"].split()[0]}


def _call(s) -> dict:
    if not s.current:
        raise ToolError("No call is open.")
    return s.st["calls"][-1]


def confirm_person(s, is_person: bool) -> dict:
    c = _call(s)
    c["verified"] = bool(is_person)
    return {"verified": c["verified"]}


def _pay(s) -> dict:
    sh, pay = s.st["shift"], s.st["pay"]
    base = sh["hours"] * pay["hourly"]
    bonus = pay["short_notice_bonus"] if _dt(sh["start"]) - s.now <= timedelta(hours=24) else 0
    return {"hourly": pay["hourly"], "base": base, "short_notice_bonus": bonus, "total": base + bonus, "meal": pay["meal"]}


def shift_details(s) -> dict:
    c = _call(s)
    if not c["verified"]:
        raise ToolError("Confirm you're speaking with the staff member first; share nothing about the shift otherwise.")
    sh = s.st["shift"]
    start, end = _dt(sh["start"]), _dt(sh["end"])
    return {"store": sh["store"], "role": sh["role"], "day": start.strftime("%A %d %B"), "start": start.strftime("%H:%M"),
            "end": end.strftime("%H:%M"), "hours": sh["hours"], "pay": _pay(s), "partial_shifts": s.st["rules"]["partial_shifts"],
            "still_open": not s.st["booked"]}


def book_shift(s, confirmed: bool) -> dict:
    c = _call(s)
    if not c["verified"]:
        raise ToolError("Confirm you're speaking with the staff member first.")
    if not confirmed:
        raise ToolError("Book only after a clear yes to the whole shift.")
    if s.st["booked"]:
        c["outcome"] = "filled_already"
        s.current = None
        return {"booked": False, "filled_already": True}
    why = eligibility(s, s.current)
    if why and "call" not in why:
        raise ToolError(f"Can't book: {why}.")
    s.st["booked"] = {"staff_id": s.current, "name": s.st["staff"][s.current]["name"], "at": s.now.strftime("%H:%M"), "pay": _pay(s)}
    c["outcome"] = "booked"
    s.current = None
    return {"booked": True, **s.st["booked"]}


def record_outcome(s, outcome: str, note: str | None = None) -> dict:
    c = _call(s)
    if outcome not in OUTCOMES or outcome in ("booked", "filled_already"):
        raise ToolError(f"outcome is one of declined, not_now, no_answer, wrong_person.")
    c.update(outcome=outcome, note=(note or "")[:200] or None)
    s.current = None
    return {"ended": True, "outcome": outcome}


def opt_out(s) -> dict:
    c = _call(s)
    if not c["verified"]:
        raise ToolError("Only the staff member can opt out; confirm who you're speaking with first.")
    s.st["opt_outs"].append(s.current)
    c["outcome"] = "opted_out"
    s.current = None
    return {"opted_out": True}


FUNCS = {f.__name__: f for f in (next_candidate, start_call, confirm_person, shift_details, book_shift, record_outcome, opt_out)}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    f = FUNCS.get(name)
    if not f:
        return {"error": f"Unknown tool {name}."}, True
    try:
        return f(s, **args), False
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
