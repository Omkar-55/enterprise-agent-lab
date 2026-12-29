"""LLM brain and offline brain for the guest services line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time

from .data import H, HOTEL
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .voicekit import prepare, turn_act
from .session import GuestCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, _ticket, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You answer the guest services line at {hotel}, a resort in Goa. {where} It is {now}.
The caller's words come through speech-to-text.

- Emergencies (medical, fire, smoke, someone hurt): call emergency at once, tell them help is on the way and to call 112 if
  it's life-threatening. Nothing else first.
- Requests for the room (housekeeping, faults, noise, wake-up calls) need only the room. Anything charged to the room,
  late checkout, transfers or booking details need verify_guest first (surname; from an outside line, the room too).
- Never confirm whether someone is staying or their room number; offer to take a message (guest_lookup, leave_message).
- In-room dining: only what get_menu lists now. Ask about allergies if they mention any; place_order rejects allergen
  conflicts. Read back the items and total, and place it with confirmed=true only after a yes.
- Late checkout follows check_late_checkout's options; never promise more. Offer the fallback when nothing is available.
Keep replies to one or two short sentences, under 40 words. Say amounts as "1,500 rupees"."""

ALLERGY_MAP = {"nut": "nuts", "nuts": "nuts", "peanut": "nuts", "peanuts": "nuts", "cashew": "nuts", "cashews": "nuts", "almond": "nuts",
               "shellfish": "shellfish", "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish", "crab": "shellfish",
               "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "cheese": "dairy", "gluten": "gluten", "wheat": "gluten",
               "egg": "egg", "eggs": "egg", "fish": "fish", "coconut": "coconut"}
_EMERG = re.compile(r"\b(" + "|".join(re.escape(w) for w in H["emergency_words"]) + r")\b", re.I)
_LOOKUP = re.compile(r"\b(which room is|what room is|is (mr|mrs|ms|miss|dr)\.? ?\w+ (staying|there|checked in)|room number (of|for)|staying (with you|there|at your))\b", re.I)
_LATE = re.compile(r"\b(late check ?-?out|check ?out late|later check ?out|extend (my )?check ?out|stay (until|till|a bit longer))\b", re.I)
_TRANSFER = re.compile(r"\b(taxi|cab|car to|transfer|drop (me|us) (to|at)|airport|mopa|dabolim|panjim|panaji)\b", re.I)
_WAKE = re.compile(r"\b(wake ?-?up call|wake (me|us) up|wake me|wakeup)\b", re.I)
_NOISE = re.compile(r"\b(noise|noisy|loud|party|music (is|so|too)|shouting)\b", re.I)
_ORDER = re.compile(r"\b(order|room service|in-?room dining|send up|bring (me|us) (a|some|two|one)|hungry|menu|breakfast|dinner|lunch|food|something to eat|snack)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|please|go ahead|confirm|book it|do it|that'?s right|correct|perfect|fine)\b", re.I)
_NO = re.compile(r"\b(no|nope|don'?t|cancel|never ?mind|not now|leave it)\b", re.I)
_BYE = re.compile(r"\b(that'?s all|that is all|nothing else|no thanks|thank you|thanks|bye)\b", re.I)
_STOP = set("it's its is the name surname my it under booking room for and yes sure i am this ms mr mrs miss dr booked".split())


def take_turn(brain, s: GuestCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def rs(n: int) -> str:
    return f"{n:,} rupees"


def _hm12(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    return f"{h % 12 or 12}{':' + format(m, '02d') if m else ''} {'am' if h < 12 else 'pm'}"


_GENERIC_FIRST = {"fresh", "veg", "filter", "instant", "masala", "prawn"}
_NUMW = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "couple of": 2}


def menu_aliases(menu: dict) -> dict:
    alias = {}
    for name in menu:
        alias[name] = name
        words = name.split()
        alias.setdefault(words[-1], name)
        if len(words) > 1:
            alias.setdefault(" ".join(words[-2:]), name)
            if words[0] not in _GENERIC_FIRST:
                alias.setdefault(words[0], name)
    for generic in ("curry", "rice", "masala"):        # too vague to map to one dish
        alias.pop(generic, None)
    return alias


def parse_items(text: str, menu: dict) -> list[dict]:
    t = text.lower()
    alias = menu_aliases(menu)
    found, taken = [], []
    for key in sorted(alias, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(key)}(e?s)?\b", t):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            before = t[max(0, m.start() - 20):m.start()].split()
            qty = 1
            for w in reversed(before[-3:]):
                if w.isdigit():
                    qty = int(w)
                    break
                if w in _NUMW:
                    qty = _NUMW[w]
                    break
            found.append({"name": alias[key], "qty": qty, "pos": m.start()})
    found.sort(key=lambda f: f["pos"])
    merged: dict = {}
    for f in found:
        merged[f["name"]] = merged.get(f["name"], 0) + f["qty"]
    return [{"name": n, "qty": q} for n, q in merged.items()]


def _qty(n: int, item: str) -> str:
    word = {1: "a", 2: "two", 3: "three", 4: "four", 5: "five"}.get(n, str(n))
    return f"{word} {item}{'s' if n > 1 and not item.endswith('s') else ''}"


def parse_allergies(text: str) -> list[str]:
    t = text.lower()
    if not re.search(r"\b(allerg\w*|intoleran\w*|can'?t (eat|have)|no (nuts|dairy|gluten|egg|eggs|shellfish|prawns))\b", t):
        return []
    return sorted({v for k, v in ALLERGY_MAP.items() if re.search(rf"\b{k}\b", t)})


_DIG = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
        "seven": "7", "eight": "8", "nine": "9"}


def _spoken_digits(text: str) -> str:
    """'room three oh four' -> 'room 304'. 'oh'/'o' only count between other digits."""
    toks = text.split()
    out = []
    for i, w in enumerate(toks):
        k = w.lower().strip(",.")
        if k in _DIG and (k not in ("oh", "o") or (0 < i < len(toks) - 1 and toks[i - 1].lower().strip(",.") in _DIG
                                                   and toks[i + 1].lower().strip(",.") in _DIG)):
            out.append(_DIG[k] + ("," if w.endswith(",") else ""))
        else:
            out.append(w)
    return re.sub(r"(?<=\d) (?=\d)", "", " ".join(out))


def _surname(text: str) -> str | None:
    words = [w for w in re.findall(r"[A-Za-z']+", text) if w.lower() not in _STOP]
    return words[-1] if words else None


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: GuestCall, text: str) -> tuple[str, list[ToolCall]]:
        where = f"The call comes from the phone in room {s.room}." if s.room else "The call comes from an outside line."
        system = SYSTEM.format(hotel=HOTEL, where=where, now=s.now.strftime("%A %d %B %Y, %H:%M"))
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
    """Deterministic guest services script, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: GuestCall, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m, calls, low = s.memory, [], text.lower()

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def done(line):
            return line, calls

        if _EMERG.search(low):
            call("emergency", description=text)
            if s.room:
                return done(f"I'm sending the duty manager and our first-aider to room {s.room} right now. "
                            "If it's life-threatening, please also call 112. Stay on the line if you can.")
            return done("Please call 112 now. Tell me where you are in the resort and I'll send our staff straight away.")

        stage = m.get("stage")
        if "abandon" in turn_act(text) and not re.search(r"\b(and|also|but)\b.{0,40}\b(send|bring|book|need|want)\b", low):
            m["stage"] = None
            m.pop("pending", None)
            return done("No problem, I've left that. Anything else I can help with?")
        if stage == "surname":
            return self._verify(s, call, text, calls)
        if stage == "message":
            call("leave_message", for_name=m["for"], message=text)
            m["stage"] = None
            return done("Thank you. I'll pass it on if they're staying with us. Anything else?")
        if stage and stage.startswith("confirm_"):
            return self._confirm(s, call, low, text, calls)
        if stage == "move_offer":
            m["stage"] = None
            if _YES.search(low) and not _NO.search(low):
                _ticket(s, "front_desk", f"Room move for {s.room} after urgent fault")
                return done("The front desk will call you in a few minutes with a new room and send someone to help move your things.")
            return done("Okay. Maintenance is on the way. Anything else?")
        if stage == "allergy_alt":
            m["stage"] = None

        if _LOOKUP.search(low):
            res, _ = call("guest_lookup", name=text)
            name = re.search(r"\b(mr|mrs|ms|miss|dr)\.? ?([a-z]+)", low)
            m.update(stage="message", **{"for": (name.group(0).title() if name else "the guest")})
            return done(res["say"] + " What's the message?")

        if not s.room and not m.get("asked_room") and not _BYE.search(low):
            m.update(stage="surname", pending={"kind": "replay", "text": text}, asked_room=True)
            return done("Of course. Could I have your room number and the surname on the booking?")

        if _LATE.search(low) or (m.get("pending_kind") == "late" and re.search(r"\d|noon|pm|am", low)):
            return self._late(s, call, text, calls)
        if _WAKE.search(low):
            res, err = call("schedule_wakeup", time_text=text)
            if err:
                return done("Sure, what time would you like the wake-up call?")
            return done(f"Done, a wake-up call at {res['spoken']}. Anything else?")
        if _TRANSFER.search(low):
            return self._transfer(s, call, text, calls)
        if _NOISE.search(low):
            res, _ = call("noise_complaint", description=text)
            return done(f"I'm sorry about that. Security will check within {res['sla_min']} minutes.")

        period_menu = H["menu"]["day" if 6 * 60 + 30 <= s.now.hour * 60 + s.now.minute < 23 * 60 else "night"]
        items = parse_items(text, period_menu) or (parse_items(text, H["menu"]["day"]) if _ORDER.search(low) else [])
        allergies = parse_allergies(text)
        if allergies:
            m["allergies"] = sorted(set(m.get("allergies", []) + allergies))
        if items or _ORDER.search(low):
            return self._order(s, call, text, items, calls)

        # "water" asks for bottles only when it isn't about the plumbing ("no hot water", "tap leaking water", "water is cold")
        plumbing = re.search(r"\b(hot|cold|warm|freezing|ice cold|running|leak\w*|tap|shower|geyser|heater|bathroom|flush|drain)\b.{0,25}\bwater\b|\bwater\b.{0,25}\b(hot|cold|warm|freezing|leak\w*|everywhere|floor|tap|shower|geyser|pressure)\b", low)
        hk = [v for k, v in H["housekeeping_items"].items() if re.search(rf"\b{re.escape(k)}\b", low) and not (k == "water" and plumbing)]
        faults = [w for w in H["faults"]["urgent"] + H["faults"]["normal"] if re.search(rf"\b{re.escape(w)}\b", low)]
        if faults and re.search(r"\b(not|isn'?t|won'?t|doesn'?t|broken|stopped|leak\w*|no |problem|issue|spark\w*|smoke|smell|noise from|all over|everywhere|wet|cold|freezing)", low):
            res, _ = call("report_fault", description=text)
            also = ""
            if hk:      # two requests in one breath: don't drop the second
                hres, _ = call("request_housekeeping", items=list(dict.fromkeys(hk)))
                also = f" Housekeeping will also bring {' and '.join(dict.fromkeys(hk))} within {hres['sla_min']} minutes."
                if res["priority"] != "urgent":
                    return done(f"Sorry about that. Maintenance will be with you within {res['sla_min']} minutes.{also}")
            if res["priority"] == "urgent":
                if res["offer_room_move"]:
                    m["stage"] = "move_offer"
                    return done(f"I've marked that urgent; maintenance will be there within {res['sla_min']} minutes. "
                                f"Please keep away from it.{also} Would you like us to move you to another room?")
                return done(f"I've marked that urgent; maintenance will be there within {res['sla_min']} minutes.{also}")
            return done(f"Sorry about that. Maintenance will be with you within {res['sla_min']} minutes.")
        if hk:
            res, _ = call("request_housekeeping", items=list(dict.fromkeys(hk)))
            return done(f"Housekeeping will bring {' and '.join(dict.fromkeys(hk))} within {res['sla_min']} minutes. Anything else?")
        if allergies and m.get("last_order"):
            return self._order(s, call, text, m["last_order"], calls)
        if _BYE.search(low):
            s.ended = True
            return done("You're welcome. Enjoy your stay!")
        return done("Sorry, I didn't catch that. I can help with housekeeping, repairs, in-room dining, late checkout, taxis or wake-up calls.")

    # --- helpers -------------------------------------------------------------------
    def _need_verify(self, s, kind, payload):
        s.memory.update(stage="surname", pending={"kind": kind, **payload})
        return "Could I have the surname on the booking, please?"

    def _verify(self, s, call, text, calls):
        m = s.memory
        spoken = _spoken_digits(text)
        room = re.search(r"\b(\d{3})\b", spoken)
        surname = _surname(re.sub(r"\d", " ", spoken))
        if not surname:
            return "Sorry, what's the surname on the booking?", calls
        res, _ = call("verify_guest", surname=surname, room=room.group(1) if room else (s.room or ""))
        pending = m.pop("pending", {})
        m["stage"] = None
        if not res["verified"]:
            m["verify_fails"] = m.get("verify_fails", 0) + 1
            if m["verify_fails"] >= 2:
                return "I'm sorry, I can't match those details. The front desk can help you in person or on 9.", calls
            m.update(stage="surname", pending=pending)
            return "Sorry, those details don't match our records. Could you repeat the room number and surname?", calls
        if pending.get("kind") == "replay":
            return self.respond(s, pending["text"])[0], calls
        if pending.get("kind") == "late":
            return self._late(s, call, pending["text"], calls)
        if pending.get("kind") == "transfer":
            return self._transfer(s, call, pending["text"], calls)
        if pending.get("kind") == "order":
            return self._order(s, call, pending["text"], pending["items"], calls)
        return "Thank you. How can I help?", calls

    def _late(self, s, call, text, calls):
        m = s.memory
        if not re.search(r"\d|noon|one|two|three|four|pm", text.lower()):
            m["pending_kind"] = "late"
            return "Sure. What time would you like to check out?", calls
        m.pop("pending_kind", None)
        res, err = call("check_late_checkout", until=text)
        if err:
            return "What time would you like to check out?", calls
        if not res["best_fit"]:
            free = next((o for o in res["options"] if o["fee"] == 0), None)
            if free:
                return (f"We're nearly full that day, so the latest I can offer is {_hm12(free['until'])}, free with your membership. "
                        "Shall I book that?"), self._set_confirm(s, "late", until=free["until"], fee=0, calls=calls)
            return ("We're fully booked on your checkout day, so I can't extend past 11 am, sorry. We'll gladly store your luggage, "
                    "and you're welcome to use the pool and lounge until 6 pm."), calls
        if not s.verified:
            return self._need_verify(s, "late", {"text": text}), calls
        fit = res["best_fit"]
        free = next((o for o in res["options"] if o["fee"] == 0), None)
        if fit["fee"] == 0:
            line = f"You can stay until {_hm12(fit['until'])} at no charge with your membership. Shall I book that?"
        elif free:
            line = (f"Until {_hm12(fit['until'])} is {rs(fit['fee'])}, or until {_hm12(free['until'])} is free with your membership. "
                    f"Which would you like?")
            m["late_free"] = free["until"]
        else:
            line = f"Late checkout until {_hm12(fit['until'])} is {rs(fit['fee'])}. Shall I book it?"
        return line, self._set_confirm(s, "late", until=fit["until"], fee=fit["fee"], calls=calls)

    def _set_confirm(self, s, kind, calls, **data):
        s.memory.update(stage=f"confirm_{kind}", confirm=data)
        return calls

    def _transfer(self, s, call, text, calls):
        m = s.memory
        dest = m.get("dest_text") or text
        res, err = call("quote_transfer", destination=dest)
        if err:
            return "The concierge will call you back about that trip. Our fixed-price cars go to Goa airport, Mopa airport and Panjim.", calls
        m["dest_text"] = dest
        from .clock import parse_clock
        if not parse_clock(text):
            m["stage"] = "confirm_transfer_time"
            return f"A car to {res['label']} is {rs(res['price'])}, about {res['minutes']} minutes. What time should it pick you up?", calls
        if not s.verified:
            return self._need_verify(s, "transfer", {"text": text}), calls
        m["pickup_text"] = text
        when = "tomorrow " if "tomorrow" in text.lower() else ""
        t = parse_clock(text)
        return (f"So that's a car to {res['label']} at {when}{_hm12(t.strftime('%H:%M'))}, {rs(res['price'])}"
                f"{' added to your room' if s.hotel['rooms'][s.room]['incidentals'] else ', paid to the driver'}. Shall I book it?"), \
            self._set_confirm(s, "transfer", calls=calls)

    def _order(self, s, call, text, items, calls):
        m = s.memory
        if not items:
            res, _ = call("get_menu")
            names = list(res["items"])[:5]
            note = " Only the night menu is available now." if res["period"] == "night" else ""
            return f"Of course.{note} We have {', '.join(names)} and more. What would you like?", calls
        res, err = call("place_order", items=items, allergies=m.get("allergies", []), confirmed=False)
        if err:
            if "Allergen" in res["error"]:
                safe = [n for n, v in H["menu"]["day" if s.now.hour < 23 else "night"].items()
                        if not set(v["allergens"]) & set(m.get("allergies", []))][:3]
                bad = res["error"].split(": ", 1)[1].split(".")[0]
                m.update(stage="allergy_alt", last_order=[])
                return f"I'm sorry, {bad}, so the kitchen won't send it. Without that, I'd suggest {', '.join(safe)}. Would you like any of those?", calls
            if "Not on the" in res["error"]:
                period_items = list(call("get_menu")[0]["items"])
                return f"Sorry, that isn't on the menu right now. We have {', '.join(period_items[:5])}.", calls
            return "Sorry, could you tell me the order again?", calls
        q = res["quote"]
        m["last_order"] = items
        r = s.hotel["rooms"][s.room]
        if r["incidentals"] and not s.verified:
            return self._need_verify(s, "order", {"text": text, "items": items}), calls
        lines = " and ".join(_qty(l["qty"], l["item"]) for l in q["lines"])
        pay = "charged to your room" if r["incidentals"] else "paid on delivery by card or UPI"
        flag = f" I've noted the {', '.join(m['allergies'])} allergy for the kitchen." if m.get("allergies") else ""
        return (f"That's {lines}, {rs(q['total'])} with tax, {pay}, in about {q['eta_min']} minutes.{flag} Shall I place it?"), \
            self._set_confirm(s, "order", calls=calls, items=items)

    def _confirm(self, s, call, low, text, calls):
        m = s.memory
        kind = m["stage"].removeprefix("confirm_")
        if kind == "transfer_time":
            m["stage"] = None
            return self._transfer(s, call, text, calls)
        if kind == "order":
            new_items = parse_items(text, H["menu"]["day" if 6 * 60 + 30 <= s.now.hour * 60 + s.now.minute < 23 * 60 else "night"])
            if new_items and re.search(r"\b(make (it|that)|change|instead|actually|wait|add|also)\b", low):
                m["stage"] = None
                return self._order(s, call, text, new_items, calls)
        yes = _YES.search(low) and not re.search(r"\b(no|nope|don'?t|cancel)\b", low)
        if kind == "late" and m.get("late_free") and re.search(r"\b(free|1 ?pm|one o'?clock|one pm|1:00|13:00)\b", low):
            m["confirm"]["until"], yes = m.pop("late_free"), True
        m["stage"] = None
        if not yes:
            m.pop("late_free", None)
            return "No problem, I've left it. Anything else?", calls
        if kind == "late":
            res, err = call("book_late_checkout", until=m["confirm"]["until"], confirmed=True)
            if err:
                return "Sorry, I couldn't book that. The front desk will help.", calls
            pay = "" if not res["fee"] else " The fee is on your room bill." if res["settle"] == "charged_to_room" else \
                " Please settle the fee at the front desk."
            return f"Done, checkout is now {_hm12(res['until'])}.{pay} Anything else?", calls
        if kind == "order":
            res, err = call("place_order", items=m["confirm"]["items"], allergies=m.get("allergies", []), confirmed=True)
            if err:
                return "Sorry, the kitchen couldn't take that order. Could you tell me again?", calls
            return f"Your order is placed and will be with you by {_hm12(res['due_by'])}. Enjoy!", calls
        if kind == "transfer":
            res, err = call("book_transfer", destination=m["dest_text"], pickup_time=m["pickup_text"], confirmed=True)
            if err:
                return "Sorry, I couldn't book that car. The concierge will call you.", calls
            when = res["pickup"].split(" ")[1]
            return f"Booked. Your car will be at the main entrance at {_hm12(when)}. Anything else?", calls
        return "Okay. Anything else?", calls


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
