"""LLM brain and offline brain for the service booking line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date, datetime

from .data import CENTRE, SERVICES, TODAY
from .dates import parse_date
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import BookingCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, normalise_reg, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You book service appointments by phone for {centre}, a car dealership workshop in Bengaluru.
Today is {today}, current time {now}. The caller's words come through speech-to-text.

Jobs you can book: periodic_service (petrol/diesel only), brake_inspection, ac_service, wheel_alignment,
ev_battery_check (EVs). Map what the caller describes to these. Accident or body damage, insurance claims or
anything else: handoff_to_advisor.

Flow: get the registration and lookup_vehicle; understand the jobs; estimate_cost; find_slots (use their preferred
day and morning/afternoon); offer at most three times; if pickup_available, ask if they want free pickup and drop;
read back day, time, jobs and estimate; book_appointment only after a clear yes (confirmed=true).
Speak in one or two short sentences, under 40 words. Say times as "Wednesday, December 30 at 11 am" and amounts as
"2,800 rupees". Never invent prices, slots or warranty terms; use the tools."""

JOB_WORDS = [
    ("ev_battery_check", r"\b(battery|range|charging)\b"),
    ("ac_service", r"\b(a\.?c\.?|air ?con\w*|not cooling|cooling)\b"),
    ("brake_inspection", r"\b(brakes?|squeak\w*|braking)\b"),
    ("wheel_alignment", r"\b(alignment|balancing|pulling|steering (vibrat|shak)\w*)\b"),
    ("periodic_service", r"\b(service|servicing|periodic|oil change|general check)\b"),
]
_ACCIDENT = re.compile(r"\b(accident|dent|scratch|bumper|body (work|damage)|insurance|claim|collision)\b", re.I)
_CANCEL = re.compile(r"\b(cancel|call off)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|please|book it|go ahead|confirm|haan|fine|perfect)\b", re.I)
_NO = re.compile(r"\b(no|nope|not needed|i'?ll drop|drop it off|myself|don'?t)\b", re.I)
_PICKUP = re.compile(r"\b(pick ?up|pickup|collect (the|my) car)\b", re.I)
_QUIT = re.compile(r"\b(never ?mind|call (you )?(back )?later|forget it|not now|leave it)\b", re.I)
# Repeat repairs, complaints and asks for a person go to an advisor, not a booking
_COMPLAINT = re.compile(r"\b(third time|second time|again after|after your (so called )?service|fed up|complain\w*|"
                        r"manager|real person|human|talk to (a|some)one|machine|useless)\b", re.I)
_ANY_SLOT = re.compile(r"\b(earliest|soonest|first available|whatever|anything|any ?time|don'?t care)\b", re.I)
_HOUR_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
               "ten": 10, "eleven": 11, "twelve": 12}
_REG = re.compile(r"[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{3,4}")


def take_turn(brain, s: BookingCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def spoken_slot(iso: str) -> str:
    dt = datetime.fromisoformat(iso)
    hour = dt.strftime("%I").lstrip("0") + (f":{dt.minute:02d}" if dt.minute else "") + (" am" if dt.hour < 12 else " pm")
    return f"{dt.strftime('%A')}, {dt.strftime('%B')} {dt.day} at {hour}"


def spoken_options(starts: list[str]) -> str:
    """'today at 1 pm or 3 pm, or Wednesday, December 30 at 9 am' instead of repeating the date."""
    groups: dict[date, list[str]] = {}
    for iso in starts:
        dt = datetime.fromisoformat(iso)
        groups.setdefault(dt.date(), []).append(spoken_slot(iso).split(" at ")[1])
    parts = []
    for d, times in groups.items():
        day = "today" if d == TODAY else "tomorrow" if (d - TODAY).days == 1 else f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}"
        parts.append(f"{day} at {' or '.join(times)}")
    return ", or ".join(parts)


def _rs(n: int) -> str:
    return f"{n:,} rupees"


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: BookingCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(centre=CENTRE, today=f"{TODAY:%A %Y-%m-%d}", now=f"{s.now_hour}:00")
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        msgs.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=400, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you repeat that?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    name = "mock"

    def respond(self, s: BookingCall, text: str) -> tuple[str, list[ToolCall]]:
        m, calls, low = s.memory, [], text.lower()

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def end(line):
            s.ended = True
            return line, calls

        if _PICKUP.search(low):
            m["pickup"] = True

        # 1. Identify the car
        if not s.reg:
            reg = _REG.search(normalise_reg(text))
            if not reg:
                return "Sorry, could you say the registration letter by letter, like K A zero three M X four five two one?", calls
            v, err = call("lookup_vehicle", registration=reg.group(0))
            if err:
                return "I couldn't find that registration. Could you repeat it letter by letter?", calls
            m["vehicle"] = v
            m["stage"] = "jobs"
            jobs = self._jobs(low, v)
            if not jobs and not _ACCIDENT.search(low) and not _CANCEL.search(low):
                return f"Thanks {v['owner_first_name']}, I have your {v['model']}. What does it need?", calls
        v = m["vehicle"]

        # 2. Things that aren't a normal booking
        if _QUIT.search(low) and not _YES.search(re.sub(_QUIT, "", low)):
            return end("No problem, nothing is booked. Call us whenever suits you. Thank you.")
        if _COMPLAINT.search(low):
            call("handoff_to_advisor", reason=("Customer complaint: " + re.sub(r"\d", "", text))[:160])
            return end("I'm sorry about that. I've passed this to a service advisor, who will call you back within "
                       "two working hours to sort it out properly. Thank you.")
        if _ACCIDENT.search(low):
            res, _ = call("handoff_to_advisor", reason=re.sub(r"\d", "", text)[:160])
            return end("I'm sorry to hear that. Body work needs an advisor to see the damage, so one will call you back "
                       f"within two working hours to arrange it. Thank you.")
        if _CANCEL.search(low) or m.get("stage") == "cancel_confirm":
            if m.get("stage") != "cancel_confirm":
                res, _ = call("list_my_bookings")
                if not res["bookings"]:
                    return "I can't see any upcoming bookings for this car. Anything else?", calls
                b = res["bookings"][0]
                m.update(stage="cancel_confirm", cancel_id=b["booking_id"])
                return f"You're booked for {', '.join(b['services'])} on {spoken_slot(b['start'])}. Shall I cancel it?", calls
            if _YES.search(low) and not _NO.search(low):
                res, _ = call("cancel_booking", booking_id=m["cancel_id"], confirmed=True)
                fee = f" A {_rs(res['fee_inr'])} late-cancellation fee applies." if res["fee_inr"] else ""
                return end(f"Done, that booking is cancelled.{fee} Thank you.")
            m["stage"] = "jobs"
            return "Okay, I've left it as it is. Anything else?", calls

        stage = m.get("stage")
        # 3. Work out the jobs, estimate, and offer slots
        if stage == "jobs":
            jobs = self._jobs(low, v) or m.get("jobs")
            if not jobs:
                return "What would you like done: a regular service, brakes, AC, wheel alignment, or something else?", calls
            m["jobs"] = jobs
            est, err = call("estimate_cost", services=jobs)
            if err:
                return "For an EV there's no engine service; I can book a battery health check instead. Shall I?", calls
            m["estimate"] = est["estimate_total"]
            return self._offer(s, m, call, low, est, calls)

        if stage == "slot":
            more = [j for j in self._jobs(low, v) if j not in m["jobs"]]
            if more:
                m["jobs"] = m["jobs"] + more
                est, _ = call("estimate_cost", services=m["jobs"])
                m["estimate"] = est["estimate_total"]
                return self._offer(s, m, call, low, est, calls)
            pick = self._pick(low, s)
            if not pick:
                if parse_date(low, TODAY) or re.search(r"\b(morning|afternoon|later|another day|other)\b", low):
                    return self._offer(s, m, call, low, None, calls)
                return "Which of those times works for you?", calls
            m["slot"] = pick
            if v["pickup_available"] and m.get("pickup") is None:
                m["stage"] = "pickup"
                return "Would you like free pickup and drop from your home?", calls
            m["stage"] = "confirm"
            return self._readback(m), calls

        if stage == "pickup":
            m["pickup"] = bool(_YES.search(low) and not _NO.search(low))
            m["stage"] = "confirm"
            return self._readback(m), calls

        if stage == "confirm":
            pick = self._pick(low, s, explicit=True)
            if pick and pick != m.get("slot"):
                m["slot"] = pick
                return self._readback(m), calls
            if _YES.search(low) and not _NO.search(low):
                res, err = call("book_appointment", slot_id=m["slot"]["slot_id"], services=m["jobs"],
                                pickup=bool(m.get("pickup") and v["pickup_available"]), confirmed=True)
                if err:
                    m["stage"] = "slot"
                    return "Sorry, that slot was just taken. Shall I find you another time?", calls
                same_day = datetime.fromisoformat(res["start"]).date() == TODAY
                note = "See you later today." if same_day else "We'll text you a reminder the day before."
                return end(f"Booked: {res['booking_id'].replace('-', ' ')}, {spoken_slot(res['start'])}. {note} Thank you!")
            m["stage"] = "slot"
            return "No problem. Would you like a different day or time?", calls

        return "Sorry, could you say that again?", calls

    # helpers --------------------------------------------------------------------------
    @staticmethod
    def _jobs(low: str, v: dict) -> list[str]:
        jobs = [j for j, pat in JOB_WORDS if re.search(pat, low)]
        if v["fuel"] == "ev":
            jobs = ["ev_battery_check" if j == "periodic_service" else j for j in jobs]
        elif "ev_battery_check" in jobs:
            jobs.remove("ev_battery_check")
        return list(dict.fromkeys(jobs))

    def _offer(self, s, m, call, low, est, calls):
        d = parse_date(low, TODAY) or TODAY
        part = "morning" if "morning" in low else "afternoon" if "afternoon" in low else "any"
        res, _ = call("find_slots", services=m["jobs"], from_date=d.isoformat(), part_of_day=part)
        slots = res["slots"]
        if not slots:
            return "I can't find a free slot in the next week for that. Could another day or time work?", calls
        m["stage"] = "slot"
        opts = spoken_options([x["start"] for x in slots])
        if est:
            jobs = " and ".join(SERVICES[j]["label"] for j in m["jobs"])
            hours = res["duration_minutes"] / 60
            free = " with your free service" if any(l["note"] for l in est["lines"]) else ""
            head = (f"{jobs[0].upper() + jobs[1:]} takes about {hours:g} hours and comes to about {_rs(est['estimate_total'])}{free}. ")
        else:
            head = ""
        first_day = datetime.fromisoformat(slots[0]["start"]).date()
        moved = f"That day's full, so the earliest is {first_day.strftime('%A')}. " if parse_date(low, TODAY) and first_day != parse_date(low, TODAY) else ""
        return f"{head}{moved}I can do {opts}. Which suits you?", calls

    @staticmethod
    def _pick(low: str, s: BookingCall, explicit: bool = False) -> dict | None:
        slots = list(s.offered.values())
        if not slots:
            return None
        if not explicit and _ANY_SLOT.search(low):
            return slots[0]
        low = re.sub(r"\b(" + "|".join(_HOUR_WORDS) + r")\s*(o'?\s?clock)\b", lambda x: str(_HOUR_WORDS[x.group(1)]), low)
        for i, w in enumerate(["first", "second", "third"]):
            if re.search(rf"\b{w}\b", low) and i < len(slots):
                return slots[i]
        hour = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", low)
        days = [x for x in slots if datetime.fromisoformat(x["start"]).strftime("%A").lower() in low]
        pool = days or slots
        if hour:
            h = int(hour.group(1)) % 12 + (12 if hour.group(3) == "pm" or (not hour.group(3) and 1 <= int(hour.group(1)) <= 5) else 0)
            hit = [x for x in pool if datetime.fromisoformat(x["start"]).hour == h]
            if hit:
                return hit[0]
        if days and not hour:
            return days[0]
        return None

    def _readback(self, m) -> str:
        jobs = " and ".join(SERVICES[j]["label"] for j in m["jobs"])
        available = m["vehicle"]["pickup_available"]
        pickup = " with pickup and drop" if m.get("pickup") and available else ""
        note = "Pickup isn't available at your address, so this is a drop-off booking. " if m.get("pickup") and not available else ""
        return f"{note}So that's {jobs} on {spoken_slot(m['slot']['start'])}{pickup}, about {_rs(m['estimate'])}. Shall I book it?"


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
