"""Travel policy, options and approvals for a corporate trip request. All data is made up.

The model never decides what's in policy. It only reads the request (where,
when, why); this module prices the options, marks each one in or out of
policy, says what needs a written reason, what is blocked, and who approves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

TODAY = date(2026, 12, 29)
HOME = "Bengaluru"

EMPLOYEES = {
    "ananya": {"name": "Ananya Rao", "grade": "L3", "team": "Sales", "manager": "Vikram Shah", "head": "Neha Kapoor"},
    "rohit": {"name": "Rohit Menon", "grade": "L5", "team": "Delivery", "manager": "Neha Kapoor", "head": "Arjun Iyer"},
    "meera": {"name": "Meera Pillai", "grade": "L7", "team": "Strategy", "manager": "Arjun Iyer", "head": "Arjun Iyer"},
}
BAND = {"L1": "staff", "L2": "staff", "L3": "staff", "L4": "manager", "L5": "manager", "L6": "director", "L7": "director"}

CITIES = {  # flight hours from Bengaluru, international?, nightly hotel cap by band, per diem per day
    "Mumbai": {"hours": 1.75, "intl": False, "cap": {"staff": 9000, "manager": 12000, "director": 18000}, "diem": 2500},
    "Delhi": {"hours": 2.8, "intl": False, "cap": {"staff": 8500, "manager": 11000, "director": 17000}, "diem": 2500},
    "Hyderabad": {"hours": 1.2, "intl": False, "cap": {"staff": 6500, "manager": 9000, "director": 14000}, "diem": 2000},
    "Singapore": {"hours": 4.5, "intl": True, "cap": {"staff": 16000, "manager": 21000, "director": 30000}, "diem": 6500},
    "London": {"hours": 10.5, "intl": True, "cap": {"staff": 22000, "manager": 28000, "director": 42000}, "diem": 9000},
}

# Departure slots for one leg on any route: (time, carrier, stops, fare factor, refundable)
SLOTS = [("06:10", "IndiSky", 0, 1.00, False), ("08:45", "Vistair", 0, 1.22, True), ("13:30", "IndiSky", 0, 0.92, False),
         ("18:20", "Vistair", 0, 1.18, True), ("21:40", "AirBlue", 1, 0.84, False)]
BASE_FARE = {"Mumbai": 5600, "Delhi": 6900, "Hyderabad": 3900, "Singapore": 21500, "London": 52000}
CABIN_FACTOR = {"economy": 1.0, "premium": 1.9, "business": 3.6}
HOTELS = {  # city: [(name, nightly rate, km from the usual office)]
    "Mumbai": [("Harbour Inn BKC", 8200, 1.2), ("Bandra Grand", 11800, 4.5), ("The Marine Palace", 24500, 14.0)],
    "Delhi": [("Aerocity Stay", 7900, 3.0), ("Connaught Suites", 10400, 1.5), ("Lutyens Royal", 26000, 6.0)],
    "Hyderabad": [("Hitec Residency", 5900, 0.8), ("Banjara Court", 8800, 6.5)],
    "Singapore": [("Marina Bay Business", 15200, 1.0), ("Orchard Plaza", 19800, 4.0)],
    "London": [("Canary Wharf Lodge", 20500, 0.6), ("Mayfair House", 39000, 7.0)],
}
LOWEST_LOGICAL_PCT = 15     # a fare may be up to 15% above the cheapest nonstop within 3 hours of the chosen time
HOTEL_BLOCK_FACTOR = 1.5    # above 1.5x the cap is not bookable at all
HEAD_APPROVAL_ABOVE = 150_000


def inr(v: float) -> str:
    v = round(v)
    s = str(abs(v))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if v < 0 else "") + "₹" + s


@dataclass
class Flight:
    id: str
    leg: str  # out | back
    day: date
    depart: str
    arrive: str
    carrier: str
    stops: int
    cabin: str
    fare: int
    refundable: bool


@dataclass
class Trip:
    traveller: str
    city: str
    out: date
    back: date
    purpose: str = ""
    prefer: str = ""  # morning | evening | ""
    flight_out: str = ""
    flight_back: str = ""
    hotel: str = ""
    reason: str = ""  # one written reason that covers every flagged item; the manager sees it next to them
    submitted: str = ""  # request id once submitted


def band(traveller: str) -> str:
    return BAND[EMPLOYEES[traveller]["grade"]]


def allowed_cabin(traveller: str, city: str) -> str:
    h, b = CITIES[city]["hours"], band(traveller)
    if b == "director" and h > 6:
        return "business"
    if b == "manager" and h > 9:
        return "premium"
    return "economy"


def flights(trip: Trip, leg: str) -> list[Flight]:
    day = trip.out if leg == "out" else trip.back
    notice = (trip.out - TODAY).days
    late_factor = 1.35 if notice < 7 else 1.12 if notice < 14 else 1.0
    hours = CITIES[trip.city]["hours"]
    cabin = allowed_cabin(trip.traveller, trip.city)
    out: list[Flight] = []
    for i, (dep, carrier, stops, f, refundable) in enumerate(SLOTS):
        for c in sorted({"economy", cabin}, key=list(CABIN_FACTOR).index):
            h, m = map(int, dep.split(":"))
            mins = h * 60 + m + round((hours + 1.5 * stops) * 60) + (330 if CITIES[trip.city]["intl"] and leg == "out" else 0)
            arrive = f"{mins // 60 % 24:02d}:{mins % 60:02d}" + (" +1" if mins >= 24 * 60 else "")
            fare = round(BASE_FARE[trip.city] * f * late_factor * CABIN_FACTOR[c] / 10) * 10
            out.append(Flight(f"{leg}-{i}-{c[0]}", leg, day, dep, arrive, carrier, stops, c, fare, refundable))
    return out


def _mins(t: str) -> int:
    h, m = map(int, t[:5].split(":"))
    return h * 60 + m


def check_flight(trip: Trip, f: Flight, options: list[Flight]) -> dict:
    """In policy, needs a reason, or blocked, with the rule that decided it."""
    cabin = allowed_cabin(trip.traveller, trip.city)
    if list(CABIN_FACTOR).index(f.cabin) > list(CABIN_FACTOR).index(cabin):
        return {"status": "blocked", "why": f"{f.cabin.title()} isn't allowed on this route for your grade "
                                            f"(allowed: {cabin})."}
    near = [o for o in options if o.cabin == f.cabin and o.stops == 0 and abs(_mins(o.depart) - _mins(f.depart)) <= 180]
    cheapest = min((o.fare for o in near), default=f.fare)
    if f.fare > cheapest * (1 + LOWEST_LOGICAL_PCT / 100):
        return {"status": "reason", "why": f"{inr(f.fare - cheapest)} above the cheapest nonstop within 3 hours "
                                           f"({inr(cheapest)}). Add a reason."}
    return {"status": "ok", "why": "Lowest logical fare." if f.fare == cheapest else
            f"Within {LOWEST_LOGICAL_PCT}% of the cheapest nonstop nearby."}


def check_hotel(trip: Trip, rate: int) -> dict:
    cap = CITIES[trip.city]["cap"][band(trip.traveller)]
    if rate > cap * HOTEL_BLOCK_FACTOR:
        return {"status": "blocked", "why": f"{inr(rate)} a night is over 1.5 times the {inr(cap)} cap. Not bookable."}
    if rate > cap:
        return {"status": "reason", "why": f"{inr(rate - cap)} a night over the {inr(cap)} cap. Add a reason."}
    return {"status": "ok", "why": f"Within the {inr(cap)} cap."}


def notice_check(trip: Trip) -> dict:
    need = 14 if CITIES[trip.city]["intl"] else 7
    days = (trip.out - TODAY).days
    if days < need:
        return {"status": "reason", "why": f"Booked {days} days ahead; policy asks for {need}. Add a reason."}
    return {"status": "ok", "why": f"Booked {days} days ahead (policy: {need})."}


def nights(trip: Trip) -> int:
    return max(0, (trip.back - trip.out).days)


def costs(trip: Trip) -> dict:
    fo = next((f for f in flights(trip, "out") if f.id == trip.flight_out), None)
    fb = next((f for f in flights(trip, "back") if f.id == trip.flight_back), None)
    hotel = next((h for h in HOTELS[trip.city] if h[0] == trip.hotel), None)
    days = nights(trip) + 1
    return {"flights": (fo.fare if fo else 0) + (fb.fare if fb else 0),
            "hotel": (hotel[1] * nights(trip)) if hotel else 0,
            "diem": CITIES[trip.city]["diem"] * days}


def lines(trip: Trip) -> list[dict]:
    """Every item that policy looks at, with its status. Items not chosen yet are 'missing'."""
    out = [{"item": "notice", "label": "Booking notice", **notice_check(trip)}]
    for leg, chosen in (("out", trip.flight_out), ("back", trip.flight_back)):
        opts = flights(trip, leg)
        f = next((x for x in opts if x.id == chosen), None)
        label = "Outbound flight" if leg == "out" else "Return flight"
        out.append({"item": f"flight_{leg}", "label": label,
                    **(check_flight(trip, f, opts) if f else {"status": "missing", "why": "Not chosen yet."})})
    if nights(trip):
        h = next((x for x in HOTELS[trip.city] if x[0] == trip.hotel), None)
        out.append({"item": "hotel", "label": "Hotel",
                    **(check_hotel(trip, h[1]) if h else {"status": "missing", "why": "Not chosen yet."})})
    return out


def approvers(trip: Trip) -> list[dict]:
    e = EMPLOYEES[trip.traveller]
    total = sum(costs(trip).values())
    chain = [{"who": e["manager"], "role": "Manager", "why": "Every trip"}]
    if CITIES[trip.city]["intl"]:
        chain.append({"who": "Travel desk", "role": "Travel desk", "why": "International: visa, insurance, forex"})
    if total > HEAD_APPROVAL_ABOVE and e["head"] != e["manager"]:
        chain.append({"who": e["head"], "role": "Department head", "why": f"Total above {inr(HEAD_APPROVAL_ABOVE)}"})
    if any(l["status"] == "reason" for l in lines(trip)):
        chain[0]["why"] += "; sees each exception and its reason"
    return chain


def can_submit(trip: Trip) -> list[str]:
    """Why the request can't go yet; empty when it can."""
    problems = []
    for l in lines(trip):
        if l["status"] == "missing":
            problems.append(f"{l['label']}: not chosen yet.")
        elif l["status"] == "blocked":
            problems.append(f"{l['label']}: {l['why']}")
    flagged = [l["label"].lower() for l in lines(trip) if l["status"] == "reason"]
    if flagged and len(trip.reason.strip()) < 10:
        problems.append("Add a reason for " + ", ".join(flagged) + " (a sentence the manager can judge).")
    if not trip.purpose.strip():
        problems.append("Purpose of the trip is missing.")
    return problems


def next_day(d: date, n: int = 1) -> date:
    return d + timedelta(days=n)
