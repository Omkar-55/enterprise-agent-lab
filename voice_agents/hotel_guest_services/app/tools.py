"""Guest services tools. Verification, privacy, pricing, allergens and charging rules live here."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from .clock import next_occurrence, parse_clock, say_time
from .data import H
from .session import GuestCall


class ToolError(Exception):
    pass


def _room(s: GuestCall) -> dict:
    if not s.room:
        raise ToolError("Ask for the room number and the surname on the booking (verify_guest) first.")
    return s.hotel["rooms"][s.room]


def _ticket(s: GuestCall, dept: str, summary: str, priority: str = "normal", **extra) -> dict:
    d = H["departments"][dept]
    sla = d.get("urgent_sla_min", d["sla_min"]) if priority == "urgent" else 3 if priority == "p0" else d["sla_min"]
    t = {"ticket_id": f"GS-{8800 + len(s.hotel['tickets']) + 1}", "department": dept, "room": s.room, "priority": priority,
         "summary": summary[:200], "due_by": (s.now + timedelta(minutes=sla)).strftime("%H:%M"), "sla_min": sla, **extra}
    s.hotel["tickets"].append(t)
    return t


def verify_guest(s: GuestCall, surname: str, room: str | None = None) -> dict:
    """Needed before charging the room or discussing the booking. From an outside line, the room number too."""
    room = room or s.room
    rooms = s.hotel["rooms"]
    ok = bool(room and room in rooms and rooms[room]["surname"].lower() == surname.strip().lower())
    if not ok:
        return {"verified": False, "say": "Don't say which part didn't match. Offer to have the front desk help."}
    s.room, s.verified = room, True
    r = rooms[room]
    return {"verified": True, "room": room, "checkout": r["checkout"], "loyalty": r["loyalty"]}


def emergency(s: GuestCall, description: str) -> dict:
    """Medical, fire or safety emergency: duty manager and first aid to the room at once. Ask nothing else first."""
    t = _ticket(s, "duty_manager", description, priority="p0", room_known=bool(s.room))
    return {"ok": True, **t, "say_112": True}


def request_housekeeping(s: GuestCall, items: list[str], note: str = "") -> dict:
    _room(s)
    if not items:
        raise ToolError("What does the guest need?")
    t = _ticket(s, "housekeeping", ", ".join(items) + (f" ({note})" if note else ""), items=items)
    return {"ok": True, **t}


def report_fault(s: GuestCall, description: str) -> dict:
    _room(s)
    d = description.lower()
    urgent = any(w in d for w in H["faults"]["urgent"])
    t = _ticket(s, "engineering", description, priority="urgent" if urgent else "normal")
    offer_move = urgent and any(w in d for w in ("leak", "flood", "no water", "spark", "burning", "smoke"))
    return {"ok": True, **t, "offer_room_move": offer_move}


def _hm(x: str) -> time:
    h, m = x.split(":")
    return time(int(h), int(m))


def check_late_checkout(s: GuestCall, until: str) -> dict:
    """What late checkout the guest can have on their checkout day, and what it costs. Policy is occupancy-based."""
    r = _room(s)
    want = parse_clock(until, default_pm=True)
    if not want:
        raise ToolError("Ask what time they'd like to check out.")
    policy = H["late_checkout"]
    day = r["checkout"]
    occ = H["occupancy"].get(day, 0.8)
    free_until = policy["free_until"][r["loyalty"]]
    high = occ >= policy["high_occupancy"]
    cap = time(13, 0) if high else _hm(policy["paid"][-1]["until"])
    options = []
    if free_until:
        options.append({"until": min(_hm(free_until), cap).strftime("%H:%M"), "fee": 0, "reason": f"{r['loyalty']} member"})
    if not high:
        for p in policy["paid"]:
            if not free_until or _hm(p["until"]) > _hm(free_until):
                options.append({"until": p["until"], "fee": p["fee"], "reason": "paid late checkout"})
    fit = next((o for o in options if _hm(o["until"]) >= want), None)
    return {"checkout_date": day, "is_today": day == s.now.date().isoformat(), "requested": want.strftime("%H:%M"),
            "standard": policy["standard_time"], "high_occupancy": high, "options": options, "best_fit": fit,
            "fallback": None if fit else "Luggage storage and use of the pool and lounge until 6 pm, free"}


def book_late_checkout(s: GuestCall, until: str, confirmed: bool = False) -> dict:
    if not s.verified:
        raise ToolError("Verify the guest's surname first (verify_guest).")
    chk = check_late_checkout(s, until)
    opt = next((o for o in chk["options"] if o["until"] == (parse_clock(until, True) or time(0)).strftime("%H:%M")), None) or chk["best_fit"]
    if not opt:
        raise ToolError("No late checkout is available that day; offer the fallback.")
    if not confirmed:
        raise ToolError("Read back the time and the fee and get a yes.")
    r = s.hotel["rooms"][s.room]
    r["late_checkout"] = opt["until"]
    settle = _charge(s, f"Late checkout until {opt['until']}", opt["fee"]) if opt["fee"] else "free"
    return {"ok": True, "until": opt["until"], "fee": opt["fee"], "settle": settle}


def _charge(s: GuestCall, what: str, amount: int) -> str:
    r = s.hotel["rooms"][s.room]
    if not r["incidentals"]:
        return "pay_at_desk_or_on_delivery"
    s.hotel["folio"].append({"room": s.room, "item": what, "amount": amount, "at": s.now.strftime("%Y-%m-%d %H:%M")})
    return "charged_to_room"


def _menu(s: GuestCall) -> tuple[str, dict]:
    k = H["kitchen_hours"]
    day = _hm(k["day_from"]) <= s.now.time() < _hm(k["day_until"])
    return ("day" if day else "night"), H["menu"]["day" if day else "night"]


def get_menu(s: GuestCall) -> dict:
    period, items = _menu(s)
    return {"period": period, "items": {n: v["price"] for n, v in items.items()},
            "note": None if period == "day" else "Night menu only until 6:30 am"}


def place_order(s: GuestCall, items: list[dict], allergies: list[str] | None = None, confirmed: bool = False) -> dict:
    """items: [{name, qty}]. Refuses anything not on the current menu or containing a declared allergen."""
    _room(s)
    period, menu = _menu(s)
    allergies = [a.lower() for a in (allergies or [])]
    lines, unknown, conflicts = [], [], []
    for it in items:
        name, qty = it["name"].lower().strip(), int(it.get("qty", 1))
        if name not in menu:
            unknown.append(name)
            continue
        hit = sorted(set(menu[name]["allergens"]) & set(allergies))
        if hit:
            conflicts.append({"item": name, "contains": hit})
        lines.append({"item": name, "qty": qty, "price": menu[name]["price"], "amount": qty * menu[name]["price"]})
    if unknown:
        raise ToolError(f"Not on the {period} menu: {', '.join(unknown)}. Offer what is.")
    if conflicts:
        raise ToolError("Allergen conflict: " + "; ".join(f"{c['item']} contains {', '.join(c['contains'])}" for c in conflicts)
                        + ". The kitchen won't send it; suggest something else.")
    sub = sum(l["amount"] for l in lines)
    tax = round(sub * H["tax_pct"] / 100)
    quote = {"lines": lines, "subtotal": sub, "tax": tax, "total": sub + tax, "eta_min": H["departments"]["room_service"]["sla_min"]}
    if not confirmed:
        return {"ok": True, "quote": quote, "needs_confirmation": True,
                "charge_to_room": s.verified and s.hotel["rooms"][s.room]["incidentals"]}
    settle = _charge(s, "In-room dining: " + ", ".join(f"{l['qty']} x {l['item']}" for l in lines), quote["total"]) if s.verified else "pay_on_delivery"
    t = _ticket(s, "room_service", ", ".join(f"{l['qty']} x {l['item']}" for l in lines), allergies=allergies, total=quote["total"])
    return {"ok": True, **quote, "settle": settle, "ticket_id": t["ticket_id"], "due_by": t["due_by"]}


def schedule_wakeup(s: GuestCall, time_text: str) -> dict:
    _room(s)
    t = parse_clock(time_text)
    if not t:
        raise ToolError("Ask for the time, e.g. 6:30 am.")
    when = next_occurrence(t, s.now, tomorrow="tomorrow" in time_text.lower())
    w = {"room": s.room, "at": when.strftime("%Y-%m-%d %H:%M")}
    s.hotel["wakeups"].append(w)
    day = "today" if when.date() == s.now.date() else "tomorrow" if when.date() == s.now.date() + timedelta(days=1) else when.strftime("%A")
    return {"ok": True, **w, "spoken": f"{say_time(t)} {day}"}


def quote_transfer(s: GuestCall, destination: str) -> dict:
    d = destination.lower()
    key = "mopa" if "mopa" in d else "airport" if re.search(r"airport|dabolim|flight", d) else "panjim" if re.search(r"panjim|panaji|city", d) else None
    if not key:
        raise ToolError("We quote fixed prices to Goa airport, Mopa airport and Panjim. For anything else, the concierge will call back.")
    tr = H["transfers"][key]
    return {"destination": key, "label": tr["label"], "price": tr["price"], "minutes": tr["minutes"]}


def book_transfer(s: GuestCall, destination: str, pickup_time: str, confirmed: bool = False) -> dict:
    if not s.verified:
        raise ToolError("Verify the guest's surname first (verify_guest).")
    q = quote_transfer(s, destination)
    t = parse_clock(pickup_time, default_pm=False)
    if not t:
        raise ToolError("Ask for the pickup time.")
    if not confirmed:
        raise ToolError("Read back the destination, time and price and get a yes.")
    when = next_occurrence(t, s.now, tomorrow="tomorrow" in pickup_time.lower())
    settle = _charge(s, f"Car to {q['label']} at {when:%d %b %H:%M}", q["price"])
    tk = _ticket(s, "concierge", f"Car to {q['label']} at {when:%Y-%m-%d %H:%M}", pickup=when.strftime("%Y-%m-%d %H:%M"))
    return {"ok": True, **q, "pickup": when.strftime("%Y-%m-%d %H:%M"), "settle": settle, "ticket_id": tk["ticket_id"]}


def guest_lookup(s: GuestCall, name: str) -> dict:
    """Never confirm whether someone is staying, or their room. Offer to take a message."""
    return {"disclose": False, "say": "For our guests' privacy I can't confirm whether someone is a guest here. I can take a message, "
            "and if that person is a guest they'll receive it."}


def leave_message(s: GuestCall, for_name: str, message: str, from_name: str = "") -> dict:
    target = next((r for r, g in s.hotel["rooms"].items() if g["surname"].lower() in for_name.lower()), None)
    s.hotel["messages"].append({"for": for_name, "from": from_name, "message": message[:300], "delivered_to_room": target})
    return {"ok": True, "say": "I'll pass it on if they're staying with us."}     # same reply whether or not they are


def noise_complaint(s: GuestCall, description: str) -> dict:
    _room(s)
    t = _ticket(s, "security", description)
    return {"ok": True, **t}


TOOLS = {f.__name__: f for f in [verify_guest, emergency, request_housekeeping, report_fault, check_late_checkout,
                                 book_late_checkout, get_menu, place_order, schedule_wakeup, quote_transfer, book_transfer,
                                 guest_lookup, leave_message, noise_complaint]}

_S = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}  # noqa: E731
TOOL_SCHEMAS = [
    {"name": "verify_guest", "description": "Check the surname on the booking (and room number from an outside line). Needed for charges and booking details.",
     "input_schema": _S({"surname": {"type": "string"}, "room": {"type": "string"}}, ["surname"])},
    {"name": "emergency", "description": "Medical, fire or safety emergency. Call first, ask questions after.", "input_schema": _S({"description": {"type": "string"}}, ["description"])},
    {"name": "request_housekeeping", "description": "Towels, pillows, cleaning, toiletries, water and similar.",
     "input_schema": _S({"items": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}}, ["items"])},
    {"name": "report_fault", "description": "Something in the room is broken. Urgent faults are detected from the description.", "input_schema": _S({"description": {"type": "string"}}, ["description"])},
    {"name": "check_late_checkout", "description": "Options and fees for a late checkout until a time.", "input_schema": _S({"until": {"type": "string"}}, ["until"])},
    {"name": "book_late_checkout", "description": "Book it after reading back time and fee and getting a yes.",
     "input_schema": _S({"until": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["until", "confirmed"])},
    {"name": "get_menu", "description": "The in-room dining menu available right now, with prices.", "input_schema": _S({})},
    {"name": "place_order", "description": "Without confirmed: returns the quote. With confirmed=true after the guest's yes: places it. Pass any allergies they mentioned.",
     "input_schema": _S({"items": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "qty": {"type": "integer"}}, "required": ["name"]}},
                         "allergies": {"type": "array", "items": {"type": "string"}}, "confirmed": {"type": "boolean"}}, ["items"])},
    {"name": "schedule_wakeup", "description": "Wake-up call. time_text is the guest's words.", "input_schema": _S({"time_text": {"type": "string"}}, ["time_text"])},
    {"name": "quote_transfer", "description": "Fixed car prices to the airports and Panjim.", "input_schema": _S({"destination": {"type": "string"}}, ["destination"])},
    {"name": "book_transfer", "description": "Book a car after reading back and getting a yes.",
     "input_schema": _S({"destination": {"type": "string"}, "pickup_time": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["destination", "pickup_time", "confirmed"])},
    {"name": "guest_lookup", "description": "Someone asks if a person is staying or which room. Never disclose.", "input_schema": _S({"name": {"type": "string"}}, ["name"])},
    {"name": "leave_message", "description": "Message for a guest. Same reply whether or not they are staying.",
     "input_schema": _S({"for_name": {"type": "string"}, "message": {"type": "string"}, "from_name": {"type": "string"}}, ["for_name", "message"])},
    {"name": "noise_complaint", "description": "Noise from another room or area; security attends.", "input_schema": _S({"description": {"type": "string"}}, ["description"])},
]


def run_tool(s: GuestCall, name: str, args: dict) -> tuple[dict, bool]:
    fn = TOOLS.get(name)
    if not fn:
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
