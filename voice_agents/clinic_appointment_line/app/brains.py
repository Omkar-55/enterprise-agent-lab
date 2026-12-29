"""LLM brain and offline brain for the clinic appointment line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date, timedelta

from .data import CLINIC
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import ClinicCall, ToolCall, Turn
from .tools import RED_FLAGS, TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401
from .voicekit import day_mentioned, prepare, turn_act, wants_earliest

SYSTEM = """You answer the appointment line of {clinic}, a family clinic. It is {now}. Caller's number: {caller}.
The caller's words come through speech-to-text.

- Call triage on the reason for the visit before offering any slot, and again if they describe new symptoms.
  Emergency: tell them to call 112 now (for thoughts of self-harm, also Tele-MANAS on 14416) and book nothing.
- Confirm who the appointment is for with find_patient (name and year of birth); new patients: register_patient.
  You can only discuss patients on the caller's own number.
- find_slots picks the right doctor. Offer at most three times, read back doctor, day and time, and book with
  confirmed=true only after a yes.
- Never give medical advice, doses or test interpretations; take a message for the doctor (message_doctor).
Keep replies to one or two short sentences, under 40 words, warm and calm."""

_YES = re.compile(r"\b(yes|yeah|yep|ok|okay|sure|please|book it|go ahead|that'?s (fine|right|good)|perfect|haan)\b", re.I)
_NO = re.compile(r"\b(no|nope|not that|another|different|later)\b", re.I)
_CANCEL = re.compile(r"\b(cancel)\b", re.I)
_RESCHED = re.compile(r"\b(reschedul\w*|move (my|the|his|her) appointment|change (the|my|his|her) (time|appointment|date))\b", re.I)
_CHECK = re.compile(r"\b(when is|what time is|check (my|his|her|the) appointment|do i have an appointment)\b", re.I)
_MED_Q = re.compile(r"\b(how (much|many) (should|can)|dose|dosage|tablets?|syrup|paracetamol|antibiotic\w*|can (i|he|she) take|medicine|report (says|shows)|blood test results?)\b", re.I)
_NEW = re.compile(r"\b(new patient|first time|never been|not registered|register)\b", re.I)
_SYMPTOM = re.compile(r"\b(pain|fever|cough|cold|rash|itch\w*|vomit\w*|headache|check[- ]?up|throat|ear|acne|bp|sugar|diabetes|follow[- ]?up|stomach|"
                      r"injur\w*|sprain|allerg\w*|breath\w*|bleed\w*|dizz\w*|faint\w*|swell\w*|skin|hair|tired|weak\w*|vaccin\w*|chest|unconscious|seizure)\b", re.I)
_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
          "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def birth_year(text: str, now_year: int) -> int | None:
    t = text.lower().replace("-", " ")
    m = re.search(r"\b(19\d\d|20[0-2]\d)\b", t)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(nineteen|twenty|two thousand( and)?)\s+(\w+)(?:\s+(\w+))?", t)
    if m:
        head = m.group(1)
        a, b = _WORDS.get(m.group(3) or "", None), _WORDS.get(m.group(4) or "", 0)
        if a is not None:
            yy = a + (b if a >= 20 and b < 10 else 0)
            return (2000 if head.startswith("two thousand") or (head == "twenty" and yy < 30) else 1900) + yy
    m = re.search(r"\bborn in (\d{2})\b", t)
    if m:
        yy = int(m.group(1))
        return 2000 + yy if yy <= now_year % 100 else 1900 + yy
    return None


def pick_time(text: str) -> str | None:
    t = text.lower().replace(".", ":")
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a m|p m)?\b", t)
    if not m or (not m.group(2) and not m.group(3) and not re.search(r"\b(at|around|by)\s+\d", t)):
        return None
    h, ap = int(m.group(1)), (m.group(3) or "").replace(" ", "")
    if h > 23:
        return None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif not ap and 1 <= h <= 7:
        h += 12                     # "at 4" in a clinic means 4 pm
    return f"{h:02d}:{m.group(2) or '00'}"


def say_slot(d: str, t: str, today: date) -> str:
    day = date.fromisoformat(d)
    when = "today" if day == today else "tomorrow" if day == today + timedelta(days=1) else day.strftime("%A %-d %B")
    h, mm = int(t[:2]), int(t[3:])
    return f"{when} at {h % 12 or 12}{':%02d' % mm if mm else ''} {'am' if h < 12 else 'pm'}"


def take_turn(brain, s: ClinicCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: ClinicCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(clinic=CLINIC, now=s.now.strftime("%A %d %B %Y, %H:%M"), caller=s.caller_id or "withheld")
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        msgs.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=300, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you say that again?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    """Deterministic appointment line, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: ClinicCall, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m, calls, low = s.memory, [], text.lower()
        today = s.now.date()
        if wants_earliest(text):
            m["earliest"] = True
        if "abandon" in turn_act(text) and not s.st["bookings"]:
            return end("Okay. Call us any time you'd like to book. Take care.")

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def say(line):
            return line, calls

        def end(line):
            s.ended = True
            return line, calls

        # 1. Red flags at any point in the call
        if any(re.search(p, low) for _, p in RED_FLAGS) or (not m.get("reason") and _SYMPTOM.search(low)):
            r, _ = call("triage", reason=text)
            if r["level"] == "emergency":
                extra = " You can also call Tele-MANAS on 14416, any time, to talk to someone." if r["flag"] == "self_harm" else ""
                return end("This could be an emergency, so please don't wait for an appointment. Call 112 now, or go to the nearest "
                           f"emergency department.{extra}")
            m["reason"] = text
            m["level"] = r["level"]

        # 2. What do they want?
        if _MED_Q.search(low) and not m.get("med_msg"):
            m["med_msg"] = True
            if not s.patient_id:
                m["pending_msg"] = text
            else:
                call("message_doctor", message=text)
                return say("I can't advise on medicines, but I've left a message for the doctor, who will call back by the end of the day. "
                           "Would you like an appointment as well?")
        if _CANCEL.search(low) or _RESCHED.search(low) or _CHECK.search(low):
            m["task"] = "cancel" if _CANCEL.search(low) else "resched" if _RESCHED.search(low) else "check"
            if m["task"] == "resched":
                d = day_mentioned(low, today)
                if d and d > today:
                    m["want_day"] = d.isoformat()
                part = next((p for p in ("morning", "afternoon", "evening") if p in low), None)
                if part:
                    m["part"] = part
        m.setdefault("task", "book")

        # 3. Who is it for?
        if not s.patient_id:
            fam = {pid: p for pid, p in s.st["patients"].items() if p["phone"] == s.caller_id}
            name = next((p["name"] for p in fam.values() if re.search(rf"\b{p['name'].split()[0].lower()}\b", low)), None)
            if not name:
                mm = re.search(r"\b(?:for|name is|this is|i am|i'm|it'?s)\s+(?:my \w+ )?([A-Z][a-z]+(?: [A-Z][a-z]+)?)", text)
                name = mm.group(1) if mm and mm.group(1).lower() not in {"me", "my", "the", "a", "an"} else None
            if not name:   # "Ravi Kumar's appointment", "Priya Nair, born 1996"
                mm = re.search(r"\b(?!Dr\b|When\b|What\b|Hi\b|Hello\b)([A-Z][a-z]+ [A-Z][a-z]+)(?='s\b|,| born| was born)", text)
                name = mm.group(1) if mm else m.get("name")
            if name:
                m["name"] = name
            by = birth_year(text, s.now.year) or m.get("by")
            if by:
                m["by"] = by
            if _NEW.search(low):
                m["new"] = True
            if not m.get("name") or not m.get("by"):
                need = "name and year of birth" if not m.get("name") and not m.get("by") else ("name" if not m.get("name") else "year of birth")
                lead = "Sure. " if m.get("reason") or m["task"] != "book" else "I can help with that. "
                return say(f"{lead}Who is the appointment for? Please tell me their {need}.")
            r, err = call("find_patient", name=m["name"], birth_year=m["by"])
            if err and m["task"] != "book":
                return end("I can only discuss appointments for patients registered on this phone number. "
                           "Please ask them to call us from their own number.")
            if err:
                if m.get("new") or m.get("asked_new"):
                    r, err = call("register_patient", name=m["name"], birth_year=m["by"])
                    if err:
                        return end("I couldn't register that. Please call the front desk during clinic hours.")
                else:
                    m["asked_new"] = True
                    m.pop("by", None)
                    return say("I can't find that name and year of birth on this phone number. Could you repeat the year of birth? "
                               "If they're new to the clinic, I can register them.")
            m["first"] = r["first_name"]
            pending = m.pop("pending_msg", None)
            if pending:
                call("message_doctor", message=pending)
                return say(f"Thanks. I can't advise on medicines, but I've left a message for the doctor about {r['first_name']}; "
                           "they'll call back by the end of the day. Would you like an appointment too?")

        first = m.get("first", "")

        # 4. Existing appointments
        if m["task"] in ("cancel", "check", "resched") and not m.get("cancel_target"):
            r, _ = call("list_appointments")
            ap = r["appointments"]
            if not ap:
                m["task"] = "book"
                return say(f"I don't see any upcoming appointment for {first}. Would you like to book one?")
            a = ap[0]
            m["cancel_target"] = a
            if m["task"] == "check":
                m["task"] = "done_check"
                return say(f"{first} is booked with {a['doctor_name']} {say_slot(a['date'], a['time'], today)}. Anything else?")
            m["stage"] = "cancel_confirm"
            verb = "move" if m["task"] == "resched" else "cancel"
            return say(f"{first} has {a['doctor_name']} {say_slot(a['date'], a['time'], today)}. Shall I {verb} it?")
        if m.get("stage") == "cancel_confirm":
            if _YES.search(low) and not re.search(r"\bno\b", low):
                a = m["cancel_target"]
                r, _ = call("cancel", date=a["date"], time=a["time"], confirmed=True)
                if m["task"] == "resched":
                    m["moved_from"] = {"doctor": a["doctor"], "date": a["date"], "time": a["time"]}
                    m["stage"] = None
                    m["reason"] = m.get("reason") or "follow-up"
                    m["task"] = "book"
                    m["from"] = m.get("want_day") or (today + timedelta(days=1)).isoformat()
                else:
                    note = " As it's within two hours, please try to give more notice next time." if r["late"] else ""
                    return end(f"Done, that appointment is cancelled.{note} Take care.")
            else:
                m["stage"] = None
                return end("Okay, I've left it as it is. Take care.")
        if m["task"] == "done_check" and not m.get("reason"):
            return end("Take care.") if re.search(r"\b(no|that'?s all|nothing)\b", low) else say("What else can I help with?")

        # 5. Booking
        if not m.get("reason"):
            if _SYMPTOM.search(low) or len(low.split()) >= 3:
                r, _ = call("triage", reason=text)
                if r["level"] == "emergency":
                    return end("This could be an emergency, so please don't wait for an appointment. Call 112 now, or go to the nearest emergency department.")
                m["reason"], m["level"] = text, r["level"]
            else:
                return say(f"What is the visit for{', ' + first if first else ''}?")

        if m.get("stage") == "confirm":
            new_t = pick_time(text)
            if "decline" in turn_act(text) and not new_t:
                return end("Okay, nothing's booked. Call back whenever you're ready.")
            if new_t or re.search(r"\b(first|second|third)\b", low) or (_NO.search(low) and not _YES.search(low)):
                m["stage"] = "offer"
            elif _YES.search(low):
                sl = m["slot"]
                r, err = call("book", doctor=sl["doctor"], date=sl["date"], time=sl["time"], confirmed=True)
                if err:
                    m["stage"] = None
                    return say("Sorry, that time has just gone. Let me find another.")
                tip = " Please bring any earlier reports." if sl["doctor"] != "dr_khan" else " Please bring the vaccination card."
                return end(f"Booked: {first} with {r['doctor_name']} {say_slot(r['date'], r['time'], today)}, reference {r['ref'].replace('-', ' ')}.{tip}")
            else:
                return say("Shall I book it?")

        if m.get("stage") == "offer":
            offered = m["offered"]
            pick = None
            for i, w in enumerate(["first", "second", "third"]):
                if re.search(rf"\b{w}\b", low) and i < len(offered):
                    pick = offered[i]
            t = pick_time(text)
            if not pick and t:
                pick = next((o for o in offered if o["time"] == t), None)
            part_said = next((p for p in ("morning", "afternoon", "evening") if p in low), None)
            refused = re.search(r"\b(none|no|not those|neither|another|other|different)\b", low)
            if refused and not pick:
                offered = []
                if "tomorrow" in low:
                    m["from"] = (today + timedelta(days=1)).isoformat()
            if not pick and part_said and offered:
                rng = {"morning": (0, 12), "afternoon": (12, 17), "evening": (17, 24)}[part_said]
                fits = [o for o in offered if rng[0] <= int(o["time"][:2]) < rng[1]]
                if "tomorrow" in low:
                    fits = [o for o in fits if o["date"] == (today + timedelta(days=1)).isoformat()]
                if fits:
                    pick = fits[0]
                else:
                    offered = m["offered"] = []
            if not pick and offered and re.search(r"\b(tomorrow)\b", low):
                pick = next((o for o in offered if o["date"] == (today + timedelta(days=1)).isoformat()), None)
            if not pick and re.search(r"\b(today)\b", low):
                pick = next((o for o in offered if o["date"] == today.isoformat()), None)
            bare = re.fullmatch(r"\s*(?:at |the )?(\d{1,2})(?::(\d{2}))?(?: one| please| is fine)?\s*", low)
            if not pick and bare and offered:
                pick = next((o for o in offered if int(o["time"][:2]) % 12 == int(bare.group(1)) % 12
                             and o["time"][3:] == (bare.group(2) or o["time"][3:])), None)
            if not pick and len(offered) == 1 and _YES.search(low):
                pick = offered[0]
            if not pick and offered and re.search(r"\b(earliest|soonest|any|whatever)\b", low):
                pick = offered[0]
            if not pick:
                part = "morning" if "morning" in low else "afternoon" if "afternoon" in low else "evening" if "evening" in low else None
                if part or _NO.search(low):
                    m["part"] = part or "any"
                    m["from"] = m.get("from") or ((today + timedelta(days=1)).isoformat() if refused and not part else None)
                    m["stage"] = None
                else:
                    return say("Which of those times suits you?")
            else:
                m["slot"] = pick
                m["stage"] = "confirm"
                return say(f"So that's {first} with {m['doc_name']} {say_slot(pick['date'], pick['time'], today)}. Shall I book it?")

        r, _ = call("find_slots", reason=m["reason"], from_date=m.get("from") or today.isoformat(), part_of_day=m.get("part", "any"))
        slots = [x for x in r["slots"] if x != m.get("moved_from")]
        if not slots:
            return end("I can't see a free slot in the next few days. The front desk will call you to fit you in.")
        m.update(offered=slots, stage="offer", doc_name=r["doctor_name"])
        if m.get("want_day"):
            day_slots = [x for x in slots if x["date"] == m["want_day"]]
            slots = day_slots or slots
            m["offered"] = slots
        if len(slots) == 1 or m.pop("earliest", False):
            m.update(slot=slots[0], stage="confirm")
            return say(f"{r['doctor_name']}, our {r['label']}, has {say_slot(slots[0]['date'], slots[0]['time'], today)} for {first}. Shall I book it?")
        urgent = "Since it's urgent, I can fit you in today. " if slots[0].get("reserved_for_urgent") else ""
        times = ", ".join(say_slot(x["date"], x["time"], today) for x in slots[:-1]) + (" or " if len(slots) > 1 else "") + say_slot(slots[-1]["date"], slots[-1]["time"], today)
        return say(f"{urgent}{r['doctor_name']}, our {r['label']}, has {times}. Which suits you?")


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
