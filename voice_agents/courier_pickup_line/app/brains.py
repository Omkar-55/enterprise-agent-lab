"""LLM brain and offline brain for the courier pickup line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date, timedelta

from .data import COMPANY
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import PickupCall, ToolCall, Turn
from .tools import PROHIBITED, TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401
from .voicekit import prepare, turn_act

SYSTEM = """You answer the pickup line of {company}, a courier in Bengaluru. It is {now}. Caller's number: {caller}.
The caller's words come through speech-to-text, so numbers may arrive as words.

- To book: check_contents first (refuse prohibited items plainly), the destination pincode, weight and if possible
  the box size, the pickup address (saved_addresses for known callers), then quote and pickup_slots.
- Read back pickup address, destination, slot and price, and book only after a yes. Payment is cash or UPI to the
  pickup agent; never take card details.
- Over 30 kg goes to freight_callback. Declared value over Rs 50,000 must be insured.
- Tracking needs the DX number. Only the sender's number can cancel, move or report a problem.
Keep replies to one or two short sentences, under 40 words."""

_YES = re.compile(r"\b(yes|yeah|yep|ok|okay|sure|please|book it|go ahead|confirm|that'?s (fine|right|good)|perfect|haan|done)\b", re.I)
_NO = re.compile(r"\b(no|nope|don'?t|not now|leave it)\b", re.I)
_TRACK = re.compile(r"\b(track\w*|where is|status|has it (reached|been delivered)|when will (it|my parcel) (reach|arrive))\b", re.I)
_CANCEL = re.compile(r"\bcancel\w*\b", re.I)
_RESCHED = re.compile(r"\b(reschedul\w*|move (the|my) pickup|change (the|my) pickup|another (day|time|slot)|pick (it )?up (later|tomorrow) instead)\b", re.I)
_ISSUE = re.compile(r"\b(damaged|broken|crushed|torn|missing|lost|not (been )?delivered|never (arrived|reached)|late|delayed)\b", re.I)
_CARD = re.compile(r"\b(credit card|debit card|card number|cvv|pay by card|card details)\b", re.I)
_EXPRESS = re.compile(r"\b(express|fastest|urgent(ly)?|as fast as)\b", re.I)
_VALUABLE = re.compile(r"\b(laptop|phone|mobile|camera|tablet|ipad|watch|electronics|tv|console|lens)\b", re.I)
_ITEMS = re.compile(r"\b(books?|clothes|clothing|documents?|papers|files|laptop|phone|mobile|shoes|gifts?|toys?|sarees?|electronics|camera|"
                    r"tablet|watch|bag|utensils|kitchen|charger|cables?|headphones|samples|parts|stationery|certificates|medicines?|keyboard)\b", re.I)
_NUM = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_TENS = {"ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def speech_digits(text: str) -> str:
    """'five six zero zero three four' -> '560034', 'double zero' -> '00', 'DX four four zero one' -> 'DX4401'."""
    t = re.sub(r"\b(double|triple)\s+(\w+)", lambda m: " ".join([_NUM.get(m.group(2).lower(), m.group(2))] * (2 if m.group(1).lower() == "double" else 3)), text, flags=re.I)
    t = re.sub(r"\b(" + "|".join(_NUM) + r")\b", lambda m: _NUM[m.group(1).lower()], t, flags=re.I)
    t = re.sub(r"(?<=\b\d) (?=\d\b)", "", t)                        # 4 0 0 0 0 1 -> 400001
    t = re.sub(r"\b(dx)\s+(\d{4})\b", r"\1\2", t, flags=re.I)
    return t


def weight_kg(text: str) -> float | None:
    t = text.lower()
    if re.search(r"\bhalf (a )?(kg|kilo)", t):
        return 0.5
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kgs|kilo|kilos|kilogram\w*)\b", t)
    if m:
        return float(m.group(1))
    m = re.search(r"\b(" + "|".join(_TENS) + r")\s*(kg|kgs|kilo|kilos)\b", t)
    if m:
        return float(_TENS[m.group(1)])
    m = re.search(r"(\d+)\s*(g|gm|gms|grams)\b", t)
    if m:
        return int(m.group(1)) / 1000
    return None


def dims(text: str) -> tuple[float, float, float] | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:cm)?\s*(?:by|x|into|\*)\s*(\d+(?:\.\d+)?)\s*(?:cm)?\s*(?:by|x|into|\*)\s*(\d+(?:\.\d+)?)", text.lower())
    return (float(m.group(1)), float(m.group(2)), float(m.group(3))) if m else None


def rupees(text: str) -> int | None:
    t = text.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|thousand|lakh|lakhs)\b", t)
    if m:
        return int(float(m.group(1)) * (100000 if m.group(2).startswith("lakh") else 1000))
    m = re.search(r"\b(" + "|".join(_TENS) + r")\s*(thousand|k)\b", t)
    if m:
        return _TENS[m.group(1)] * 1000
    m = re.search(r"(?:rs\.?|₹|rupees|worth|value)\s*(\d{3,7})\b|\b(\d{3,7})\s*(?:rs|rupees)\b", t)
    if m:
        return int(m.group(1) or m.group(2))
    return None


def say_slot(slot: str, today: date) -> str:
    d, span = slot.split(" ")
    a, b = span.split("-")
    day = date.fromisoformat(d)
    when = "today" if day == today else "tomorrow" if day == today + timedelta(days=1) else day.strftime("%A")

    def h(x):
        hh = int(x[:2])
        return f"{hh % 12 or 12} {'am' if hh < 12 else 'pm'}"
    return f"{when} {h(a)} to {h(b)}"


def take_turn(brain, s: PickupCall, text: str) -> Turn:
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

    def respond(self, s: PickupCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(company=COMPANY, now=s.now.strftime("%A %d %B %Y, %H:%M"), caller=s.caller_id or "withheld")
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
    """Deterministic pickup line, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: PickupCall, text: str) -> tuple[str, list[ToolCall]]:
        m, calls = s.memory, []
        today = s.now.date()
        acts = turn_act(text)
        spoken = speech_digits(prepare(text))
        low = spoken.lower()
        pre = ""

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def say(line):
            return (pre + line).strip(), calls

        def end(line):
            s.ended = True
            return say(line)

        if _CARD.search(low) and not m.get("card_said"):
            m["card_said"] = True
            pre = "I can't take card details on the phone; you can pay the pickup agent in cash or by UPI. "

        if "abandon" in acts and not s.st["bookings"]:
            return end("Okay, no problem. Thanks for calling Dakshin Express.")

        awb = re.search(r"\bdx\s?(\d{4})\b", low)
        if awb:
            m["awb"] = "DX" + awb.group(1)

        if not m.get("task"):
            if _CANCEL.search(low):
                m["task"] = "cancel"
            elif _RESCHED.search(low):
                m["task"] = "resched"
            elif _ISSUE.search(low) and not _ITEMS.search(low):
                m["task"] = "issue"
                m["kind"] = "damaged" if re.search(r"damaged|broken|crushed|torn", low) else "late" if re.search(r"late|delayed", low) else "missing"
            elif _TRACK.search(low) or (awb and not _ITEMS.search(low)):
                m["task"] = "track"
            else:
                m["task"] = "book"

        # ---- existing shipments --------------------------------------------------------------------------------
        if m["task"] in ("track", "cancel", "resched", "issue"):
            if m.get("done"):
                return end("Thanks for calling. Have a good day.") if _NO.search(low) or re.search(r"that'?s (all|it)|nothing", low) else say("What else can I do for you?")
            if not m.get("awb"):
                mine = {k: v for k, v in s.st["shipments"].items() if v["sender"] == s.caller_id}
                by_city = [k for k, v in mine.items() if v.get("to_city", "").lower() in low]
                if len(by_city) == 1 or (len(mine) == 1 and m.get("asked_awb")):
                    m["awb"] = (by_city or list(mine))[0]
                elif m.get("asked_awb") and m.get("city_said"):
                    pass
                else:
                    m["asked_awb"] = True
                    m["city_said"] = m.get("city_said") or next((v["to_city"] for v in mine.values() if v.get("to_city", "").lower() in low), None)
                    return say("What's the shipment number? It starts with DX.")
            if not m.get("awb"):
                return say("I couldn't find it without the number. It's in the SMS we sent when it was picked up, starting with DX.")
            if m["task"] == "track":
                r, err = call("track", awb=m["awb"])
                m["done"] = True
                if err:
                    m.pop("awb"), m.pop("done")
                    return say("I can't find that number. Could you read it again? It starts with DX and has four digits.")
                if r["status"] == "in_transit":
                    eta = date.fromisoformat(r["eta"])
                    return say(f"It's on its way to {r['to_city']}; last scanned at the {r['last_scan'].split(',')[0]}, and due {eta.strftime('%A %-d %B')}. Anything else?")
                if r["status"] == "delivered":
                    return say(f"It was delivered in {r['to_city']} on {date.fromisoformat(r['delivered_on']).strftime('%-d %B')}. Anything else?")
                if r["status"] == "pickup_scheduled":
                    return say(f"The pickup is booked for {say_slot(r['slot'], today)}. Anything else?")
                return say(f"That shipment is {r['status'].replace('_', ' ')}. Anything else?")
            if m["task"] == "issue":
                r, err = call("report_issue", awb=m["awb"], kind=m.get("kind", "missing"), details=text)
                m["done"] = True
                if err:
                    return end("I can only take that from the sender's registered number. Please ask them to call us." if "sender" in r["error"]
                               else "I can't find that shipment number. Please check it and call again.")
                return say(f"I'm sorry about that. I've raised {r['ref'].replace('-', ' ')}; a claims executive will call within 24 hours. Please keep the box and packing. Anything else?")
            if m["task"] == "cancel":
                if m.get("stage") != "cancel_confirm":
                    r, err = call("track", awb=m["awb"])
                    if err:
                        m.pop("awb")
                        return say("I can't find that number. Could you read it again?")
                    m["stage"] = "cancel_confirm"
                    return say(f"Cancel the pickup for {m['awb'].replace('DX', 'DX ')}?")
                if _YES.search(low) and not _NO.search(low):
                    r, err = call("cancel_pickup", awb=m["awb"], confirmed=True)
                    if err:
                        return end("Only the sender's registered number can cancel it." if "sender" in r["error"] else
                                   "It's already been picked up, so it can't be cancelled now. You can refuse it at delivery or call us to return it.")
                    return end("Done, that pickup is cancelled. Nothing will be charged.")
                return end("Okay, I've left the pickup as it is.")
            if m["task"] == "resched":
                if not m.get("offered"):
                    r, err = call("track", awb=m["awb"])
                    if err:
                        m.pop("awb")
                        return say("I can't find that number. Could you read it again?")
                    slots = [x for x in call("pickup_slots")[0]["slots"] if x != r.get("slot")]
                    m["offered"] = slots
                    if not self._pick_slot(low, slots, today):
                        return say("I can move it to " + ", ".join(say_slot(x, today) for x in slots[:3]) + ". Which suits you?")
                pick = self._pick_slot(low, m["offered"], today)
                if not pick:
                    return say("Which of those slots suits you?")
                r, err = call("reschedule_pickup", awb=m["awb"], slot=pick)
                if err:
                    return end("Only the sender's registered number can move it." if "sender" in r["error"] else
                               "That pickup has already happened, so it can't be moved.")
                return end(f"Done, the pickup is now {say_slot(pick, today)}.")

        # ---- booking -------------------------------------------------------------------------------------------
        if m.get("stage") == "confirm":
            if "decline" in turn_act(text) or re.fullmatch(r"\W*(no|nope|nahi)\W*|.*\bon second thoughts?,? no\b.*", low):
                return end("Okay, nothing's booked. Call back whenever you want to send it.")
            if _YES.search(low) and not re.search(r"\bno\b", low):
                q = m["quote"]
                r, err = call("book_pickup", pickup_line=m["addr"]["line"], pickup_pincode=m["addr"]["pincode"], to_pincode=m["to_pin"],
                              contents=m["contents"], weight_kg=q["chargeable_kg"], slot=m["slot"], express=q["express"], insured=m.get("insured", False), confirmed=True)
                if err:
                    m["stage"], m["slot"], m["offered"] = None, None, None
                    return say("Sorry, I couldn't book that slot. Let me check the open slots again.")
                return end(f"Booked. Your shipment number is {r['awb'].replace('DX', 'DX ')}. Please keep the parcel packed and pay the agent ₹{r['price']} by cash or UPI.")
            m["stage"] = "slot" if re.search(r"today|tomorrow|morning|afternoon|evening|thursday|first|second|third", low) else None
            if not m["stage"]:
                return say("No problem. What would you like to change?")

        # 1. contents, checked every time something is described
        cleaned = re.sub(r"\b(without|except|minus|removed|took out|taken out|not sending|no)\s+(the\s+|a\s+|my\s+)?[a-z]+( (bank|banks|spray|sprays|food))?\b", "", low)
        if any(re.search(p, cleaned) for _, p in PROHIBITED) or (not m.get("contents") and (_ITEMS.search(cleaned) or m.get("asked") == "contents")):
            val = rupees(spoken) or m.get("value")
            r, _ = call("check_contents", contents=cleaned, declared_value=val)
            if not r["allowed"]:
                m.pop("contents", None)
                m["asked"] = "contents"
                return say(f"Sorry, we can't carry {r['reason']}. If you take that out, what else is going in the parcel?")
            m["contents"] = cleaned
            m["notes"] = r["notes"]
            if val:
                m["value"] = val
        bare = re.search(r"\b\d{3,7}\b", spoken.replace(",", ""))
        if m.get("asked") == "value" and (rupees(spoken) or bare):
            m["value"] = rupees(spoken) or int(bare.group(0))
            r, _ = call("check_contents", contents=m["contents"], declared_value=m["value"])
        if _EXPRESS.search(low):
            m["express"] = True
        pins = re.findall(r"\b(\d{6})\b", spoken)
        w, d3 = weight_kg(spoken), dims(spoken)
        if w:
            m["weight"] = w
        if d3:
            m["dims"] = d3
        if m.get("asked") == "dims" and re.search(r"skip|not sure|don'?t know|no idea|small|normal", low):
            m["dims_skipped"] = True
        for p in pins:
            if m.get("asked") == "address" or (m.get("asked") == "to" and m.get("to_pin")):
                m["new_addr"] = {"line": text, "pincode": p}
            elif not m.get("to_pin"):
                m["to_pin"] = p

        boxes = re.search(r"\b(\d+)\s*(?:boxes|parcels|packages|cartons|bags)\b(?:\s*of\s*(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilos?))?", low)
        if boxes and int(boxes.group(1)) >= 2:
            each = float(boxes.group(2) or m.get("weight") or 0)
            if int(boxes.group(1)) * each > s.st["max_kg"] or int(boxes.group(1)) > 3:
                call("freight_callback", reason=f"{boxes.group(1)} boxes{f' of {each:g} kg' if each else ''} to {m.get('to_pin') or 'a destination to confirm'}")
                return end(f"For {boxes.group(1)} boxes, our freight desk gives a better price than separate parcels. I've asked them to call you back today.")
        if not m.get("contents"):
            m["asked"] = "contents"
            return say("Sure. What's in the parcel?")
        if m["notes"] and not m.get("notes_said"):
            m["notes_said"] = True
            pre += "Medicines are fine, but a copy of the prescription must go in the parcel. "
        if _VALUABLE.search(m["contents"]) and not m.get("value") and m.get("asked") != "value":
            m["asked"] = "value"
            return say("Roughly what is it worth?")
        if m.get("value", 0) > s.st["insure_over"] and "insured" not in m:
            if m.get("asked") == "insure":
                if _YES.search(low) and not re.search(r"\bno\b", low):
                    m["insured"] = True
                else:
                    return end("I understand. Anything worth over ₹50,000 has to be insured, so I can't book it without that.")
            else:
                m["asked"] = "insure"
                return say("As it's worth over ₹50,000, it has to be insured; the agent adds the premium at pickup. Is that okay?")
        if not m.get("to_pin"):
            if m.get("asked") == "to" and re.search(r"\b(leave it|forget it|never mind|no thanks|cancel)\b", low):
                return end("Okay. Sorry we couldn't help with this one.")
            m["asked"] = "to"
            return say("Which pincode is it going to?")
        if not m.get("to_checked"):
            r, _ = call("check_pincode", pincode=m["to_pin"])
            if not r["serviceable"]:
                bad = m.pop("to_pin")
                m["asked"] = "to"
                return say(f"Sorry, we don't deliver to {' '.join(bad)} yet. Is there another pincode, or should I leave it?") if not m.get("bad_pin") else \
                    end("Sorry, we can't deliver there yet.")
            m["to_checked"], m["city"] = True, r["city"]
        if not m.get("weight"):
            m["asked"] = "weight"
            return say(f"Going to {m['city']}. Roughly how heavy is it, in kilos?")
        if not m.get("dims") and not m.get("dims_skipped"):
            if m.get("asked") == "dims":
                m["dims_skipped"] = True
            else:
                m["asked"] = "dims"
                return say("And the box size, length by width by height in centimetres? Say skip if you're not sure.")
        if not m.get("addr"):
            r, _ = call("saved_addresses") if "addrs" not in m else ({"addresses": m["addrs"]}, False)
            m["addrs"] = r["addresses"]
            if m.get("new_addr"):
                m["addr"] = m["new_addr"]
            elif m["addrs"]:
                pick = next((k for k in m["addrs"] if k in low), None) or next((k for k, a in m["addrs"].items()
                                                                              if any(w.lower() in low for w in a["line"].replace(",", " ").split() if len(w) > 4)), None)
                if pick:
                    m["addr"] = {**m["addrs"][pick], "name": pick}
                elif m.get("asked") == "address" and re.search(r"\b(new|different|another|other)\b", low):
                    m["addrs"] = {}
                    return say("Please tell me the pickup address with its pincode.")
                else:
                    m["asked"] = "address"
                    opts = " or ".join(f"{k} in {a['line'].split(',')[-1].strip()}" for k, a in m["addrs"].items())
                    return say(f"Shall we pick it up from {opts}?")
            else:
                m["asked"] = "address"
                return say("What's the pickup address, with its pincode?")
            pp = s.st["pincodes"].get(m["addr"]["pincode"])
            if not pp or pp["zone"] != "A":
                m.pop("addr"), m.pop("new_addr", None)
                return say("Sorry, we only pick up within Bengaluru. Is there a Bengaluru address we can collect from?")
        if not m.get("quote"):
            l_, w_, h_ = m.get("dims") or (None, None, None)
            r, err = call("quote", weight_kg=m["weight"], to_pincode=m["to_pin"], length_cm=l_, width_cm=w_, height_cm=h_, express=bool(m.get("express")))
            if err and "freight" in r["error"]:
                call("freight_callback", reason=f"{m['weight']} kg parcel to {m['to_pin']}")
                return end("That's over our 30 kilo limit for a parcel, so I've asked our freight desk to call you back today with a price.")
            if err:
                m["express"] = False
                r, err = call("quote", weight_kg=m["weight"], to_pincode=m["to_pin"], length_cm=l_, width_cm=w_, height_cm=h_, express=False)
                pre += "Express isn't available there, so this is standard. "
            m["quote"] = r
        if not m.get("slot"):
            if not m.get("offered"):
                m["offered"] = call("pickup_slots")[0]["slots"]
                q = m["quote"]
                vol = f" It's charged as {q['chargeable_kg']:g} kilos because of the box size." if q["volumetric_kg"] > m["weight"] else ""
                m["stage"] = "slot"
                return say(f"That's ₹{q['price']}, reaching {q['city']} in about {q['days']} days.{vol} Pickup: "
                           + ", ".join(say_slot(x, today) for x in m["offered"][:3]) + ". Which suits you?")
            pick = self._pick_slot(low, m["offered"], today)
            if not pick:
                return say("Which pickup slot suits you?")
            m["slot"] = pick
        if m.get("stage") == "slot" and m.get("slot") and m.get("confirm_said") and (pk := self._pick_slot(low, m["offered"], today)):
            m["slot"] = pk
        m["stage"], m["confirm_said"] = "confirm", True
        a, q = m["addr"], m["quote"]
        where = a.get("name") or a["line"].split(",")[0]
        return say(f"So: pickup from {where}, {say_slot(m['slot'], today)}, to {q['city']} {' '.join(m['to_pin'])}, ₹{q['price']} to the agent by cash or UPI. Shall I book it?")

    @staticmethod
    def _pick_slot(low: str, offered: list[str], today: date) -> str | None:
        for i, w in enumerate(["first", "second", "third", "fourth"]):
            if re.search(rf"\b{w}\b", low) and i < len(offered):
                return offered[i]
        day = today.isoformat() if "today" in low else (today + timedelta(days=1)).isoformat() if "tomorrow" in low else \
            (today + timedelta(days=2)).isoformat() if re.search(r"thursday|day after", low) else None
        part = "10:00" if re.search(r"morning|\b10\b|\b11\b|before (noon|lunch)", low) else "14:00" if re.search(r"afternoon|evening|\b(2|3|4|5) ?(pm)?\b|after lunch", low) else None
        fits = [x for x in offered if (not day or x.startswith(day)) and (not part or x.split(" ")[1].startswith(part))]
        return fits[0] if (day or part) and fits else None


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
