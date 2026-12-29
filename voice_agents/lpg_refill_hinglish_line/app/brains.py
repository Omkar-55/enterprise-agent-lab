"""LLM brain and offline brain for the refill line. Both use the same tools; both reply in the caller's language mix."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date

from .data import AGENCY, G
from .hinglish import DIGIT_WORDS, hear
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .voicekit import prepare
from .session import RefillCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You answer the cooking gas refill line of {agency} in {city}. It is {now}. Caller ID: {caller}.
Callers speak Hindi, English or a mix; speech-to-text may give Devanagari or Roman letters with odd spellings.
Reply in the caller's own mix: Roman-script Hinglish if they use Hindi, English if they use English. Never Devanagari.

- Gas leak or smell of gas: call report_leak first, before anything else, then give its safety steps and the helpline.
- Identify the consumer: identify_consumer with no arguments (caller ID); if not found, ask for the 7-digit consumer number.
- Booking: check_refill first and follow it exactly (15-day gap, open booking, KYC). Ask subah or shaam, read back the
  day, slot and price (and that no subsidy will come if the quota is used), then book_refill with confirmed=true only
  after a clear yes ("haan", "theek hai", "yes").
- If the delivery person asked for extra money: log_complaint kind extra_money and tell them only the bill amount is due.
- Address change, transfer, new connection, or wanting a person: request_agency_callback.
Keep replies to one or two short sentences, under 40 words. Amounts as "905 rupees" / "905 rupaye"."""

_DAY_HI = ["Somvar", "Mangalvar", "Budhvar", "Guruvar", "Shukravar", "Shanivar", "Ravivar"]
_SLOT_HI = {"subah": "subah 9 se 1 baje ke beech", "shaam": "shaam 3 se 7 baje ke beech"}
_SLOT_EN = {"subah": "in the morning, 9 am to 1 pm", "shaam": "in the evening, 3 to 7 pm"}
_STYLE_NEUTRAL = {"ok", "okay", "yes", "no", "yeah", "sure", "done", "fine", "please", "thanks", "thank", "you", "confirm"}


def take_turn(brain, s: RefillCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1), heard_as=s.memory.get("last_heard", ""))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def day_words(iso: str, style: str) -> str:
    d = date.fromisoformat(iso)
    if style == "hi":
        return f"{_DAY_HI[d.weekday()]}, {d.day} {d.strftime('%B')}"
    return d.strftime("%A, %-d %B")


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: RefillCall, text: str) -> tuple[str, list[ToolCall]]:
        h = hear(text, s.now.date())
        s.memory["last_heard"] = h.text
        system = SYSTEM.format(agency=AGENCY, city=G["city"], now=s.now.strftime("%A %d %B %Y, %H:%M"), caller=s.caller_id or "withheld")
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        # The model sees both what was said and the normaliser's reading, which helps with Devanagari and odd spellings.
        note = f"{text}\n[normalised: {h.text}]" if h.text != text.lower().strip() else text
        msgs.append({"role": "user", "content": note})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=300, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Maaf kijiye, phir se boliye?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK_HI, calls


class MockBrain:
    """Deterministic refill line on top of the Hinglish normaliser, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: RefillCall, raw: str) -> tuple[str, list[ToolCall]]:
        m, calls = s.memory, []
        h = hear(prepare(raw), s.now.date())
        if "status" in h.intents and "book" in h.intents and re.search(r"\b(kiya tha|kar diya tha|kiya hua|booked|had booked|already booked)\b", h.text):
            h.intents.remove("book")      # "booking kiya tha, aaya nahi" is about an existing booking
        m["last_heard"] = h.text
        words = set(re.findall(r"[a-z]+", h.text))
        neutral = _STYLE_NEUTRAL | set(DIGIT_WORDS) | {"ji", "double", "number", "consumer", "my", "is", "it"}
        if not (h.style == "en" and words and words <= neutral) or "style" not in m:
            m["style"] = h.style
        hi = m["style"] == "hi"

        def say(en: str, hin: str) -> tuple[str, list]:
            line = hin if hi else en
            if h.angry and not re.match(r"(maaf|sorry|i'm sorry|pareshani)", line, re.I):
                line = ("Maaf kijiye, aapko baar baar call karna pada. " if hi else "I'm sorry you've had to chase this. ") + line
            return line, calls

        def end(en: str, hin: str) -> tuple[str, list]:
            s.ended = True
            return say(en, hin)

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        # 1. Safety first: a leak needs no identification and no other questions.
        if "leak" in h.intents:
            r, _ = call("report_leak", detail=raw)
            return end(
                f"Please turn off the regulator, don't switch any lights on or off, no flame, and open the windows. "
                f"An emergency mechanic is coming within an hour. If it's strong, go outside and call {r['helpline']}.",
                f"Turant regulator band kijiye, koi switch on ya off mat kijiye, aag mat jalaiye, khidkiyan khol dijiye. "
                f"Emergency mechanic ek ghante mein aa raha hai. Smell zyada ho to bahar jaiye aur {r['helpline']} par call kijiye.")

        # 2. Who is calling
        if not s.consumer_no:
            if m.get("stage") != "ask_consumer":
                m["pending"] = h.intents or m.get("pending") or []
                m["pending_part"], m["pending_day"] = h.part, h.day
                r, _ = call("identify_consumer")
                if not r.get("found"):
                    m["stage"] = "ask_consumer"
                    if len(h.digits) < 7:
                        return say("I can't find this mobile number. Could you read me the 7-digit consumer number on your gas card?",
                                   "Yeh mobile number registered nahi hai. Gas card par 7 digit ka consumer number bata dijiye?")
            if m.get("stage") == "ask_consumer":
                digits = h.digits[-7:] if len(h.digits) >= 7 else ""
                r, err = call("identify_consumer", consumer_no=digits) if digits else ({}, True)
                if err:
                    m["tries"] = m.get("tries", 0) + 1
                    if m["tries"] >= 2:
                        call("request_agency_callback", reason="Couldn't identify the caller on the refill line")
                        return end("I couldn't find that number. The agency will call you back within 4 working hours.",
                                   "Number nahi mil raha. Agency se aapko 4 ghante ke andar call aayega.")
                    return say("I couldn't find that one. Please read the 7 digits again, one by one.",
                               "Yeh number nahi mila. Ek ek karke 7 digit phir se boliye?")
                m["stage"] = None
                h.intents = h.intents or m.pop("pending", [])
                h.part = h.part or m.pop("pending_part", None)
                h.day = h.day or m.pop("pending_day", None)
            else:
                h.intents = h.intents or m.pop("pending", [])
            first = s.books["consumers"][s.consumer_no]["name"].split()[0]
            if not h.intents:
                return say(f"Thank you, {first}ji. How can I help: a refill booking, delivery status or a complaint?",
                           f"Dhanyavaad {first}ji. Batayiye, cylinder booking, delivery status ya koi complaint?")

        # 3. Things that come before a booking
        if "extra_money" in h.intents:
            r, _ = call("log_complaint", kind="extra_money", detail=raw)
            return say(f"I'm sorry. Only the bill amount of {G['cylinder']['price']} rupees is payable; nothing extra. "
                       f"I've logged complaint {r['id']} and the agency will act on it within 24 hours.",
                       f"Maaf kijiye. Sirf bill ke {G['cylinder']['price']} rupaye dene hain, ek rupaya bhi extra nahi. "
                       f"Complaint {r['id']} darj ho gayi hai, agency 24 ghante mein action legi.")
        if "agent" in h.intents or (h.angry and not h.intents and m.get("stage") is None):
            call("request_agency_callback", reason=("Caller upset; wants a person. " + raw)[:200])
            return end("I'm sorry about the trouble. Someone from the agency will call you within 4 working hours.",
                       "Pareshani ke liye maaf kijiye. Agency se koi aapko 4 ghante ke andar call karega.")
        if "address" in h.intents:
            r, _ = call("request_agency_callback", reason="Address change, transfer or new connection: " + raw)
            return end("That needs documents at the agency. They'll call you within 4 working hours; keep your gas card and address proof ready.",
                       "Iske liye agency mein documents lagenge. Agency 4 ghante mein call karegi; gas card aur address proof tayyar rakhiye.")

        stage = m.get("stage")
        if stage == "cancel_confirm":
            m["stage"] = None
            if h.yes and not h.no:
                r, err = call("cancel_booking", confirmed=True)
                return end("Done, the booking is cancelled.", "Theek hai, booking cancel ho gayi.")
            return say("Okay, I've kept the booking.", "Theek hai, booking waisi hi rahegi.")

        if "cancel" in h.intents:
            st, _ = call("booking_status")
            if not st["open"]:
                return say("There's no open booking to cancel.", "Koi booking open nahi hai.")
            if st.get("status") == "out_for_delivery":
                return say("It's already out for delivery, so I can't cancel it now. You can refuse it at the door.",
                           "Cylinder delivery ke liye nikal chuka hai, ab cancel nahi hoga. Aap darwaze par mana kar sakte hain.")
            m["stage"] = "cancel_confirm"
            return say(f"You have booking {st['id']} for {day_words(st['day'], 'en')}. Cancel it?",
                       f"Aapki booking {st['id']} {day_words(st['day'], 'hi')} ki hai. Cancel kar doon?")

        if "status" in h.intents:
            st, _ = call("booking_status")
            if not st["open"]:
                m["stage"] = "offer_book"
                return say("You have no open booking. Shall I book a refill?", "Abhi koi booking nahi hai. Cylinder book kar doon?")
            when = "today" if st.get("delivery_date") == s.now.date().isoformat() else day_words(st.get("delivery_date") or st["day"], "en")
            when_hi = "aaj" if when == "today" else day_words(st.get("delivery_date") or st["day"], "hi")
            sl = st.get("slot", "shaam")
            if st.get("status") == "out_for_delivery":
                return say(f"It's out for delivery and should reach you {when} {_SLOT_EN[sl]}.",
                           f"Aapka cylinder delivery par nikal chuka hai, {when_hi} {_SLOT_HI[sl]} pahunch jayega.")
            return say(f"Booking {st['id']} is for {when} {_SLOT_EN[sl]}.", f"Booking {st['id']} {when_hi} {_SLOT_HI[sl]} ke liye hai.")

        if "price" in h.intents and "book" not in h.intents and stage not in ("slot", "confirm"):
            chk, _ = call("check_refill")
            sub = (f" and a {G['subsidy']['amount']} rupee subsidy goes to your bank account" if chk.get("subsidy") else "")
            sub_hi = (f", aur {G['subsidy']['amount']} rupaye subsidy bank mein aayegi" if chk.get("subsidy") else "")
            return say(f"A {G['cylinder']['size']} refill is {G['cylinder']['price']} rupees on delivery{sub}. Shall I book one?",
                       f"{G['cylinder']['size']} cylinder delivery par {G['cylinder']['price']} rupaye ka hai{sub_hi}. Book kar doon?")

        # 4. Booking
        if stage == "confirm":
            if h.part or h.day:
                m["part"] = h.part or m["part"]
                if h.day:
                    m["day"] = max(h.day, date.fromisoformat(m["earliest"])).isoformat()
                return self._readback(m, say)
            if h.yes and not h.no:
                r, err = call("book_refill", slot=m["part"], day=m["day"], confirmed=True)
                if err:
                    m["stage"] = None
                    return say("Sorry, I couldn't book that. The agency will call you back.", "Maaf kijiye, booking nahi ho payi. Agency call karegi.")
                return end(f"Booked, number {r['id']}. Please pay only the bill amount on delivery. Thank you!",
                           f"Booking ho gayi, number {r['id']}. Delivery par sirf bill ka amount dijiye. Dhanyavaad!")
            if h.no:
                m["stage"] = None
                return say("Okay, I haven't booked it. Anything else?", "Theek hai, booking nahi ki. Aur kuch?")
            return say("Shall I book it, yes or no?", "Book kar doon, haan ya nahi?")

        if stage == "slot":
            part = h.part or ("subah" if re.search(r"\b(first|pehla|pehli)\b", h.text) else "shaam" if re.search(r"\b(second|dusra|doosra)\b", h.text) else None)
            if h.day:
                m["day"] = max(h.day, date.fromisoformat(m["earliest"])).isoformat()
            if not part:
                return say("Morning or evening?", "Subah ya shaam?")
            m["part"] = part
            return self._readback(m, say)

        if "book" in h.intents or (stage == "offer_book" and h.yes and not h.no):
            chk, _ = call("check_refill")
            if not chk["can_book"]:
                why = chk["reason"]
                if why == "too_soon":
                    return say(f"Your last cylinder came on {day_words(chk['last_delivery'], 'en')}. You can book again from {day_words(chk['book_from'], 'en')}.",
                               f"Pichhla cylinder {day_words(chk['last_delivery'], 'hi')} ko aaya tha. Agli booking {day_words(chk['book_from'], 'hi')} se ho payegi.")
                if why == "open_booking":
                    m["stage"] = None
                    return say("You already have a booking open; I can tell you its status.",
                               "Aapki ek booking pehle se open hai; uska status bata sakta hoon.")
                call("request_agency_callback", reason="KYC pending; refill requested")
                return end("Your KYC isn't complete, so I can't book yet. The agency will call you about the documents.",
                           "Aapka KYC pending hai, isliye booking abhi nahi ho sakti. Agency documents ke liye call karegi.")
            m.update(earliest=chk["earliest"], subsidy=chk["subsidy"], price=chk["price"],
                     day=max(h.day or date.fromisoformat(chk["earliest"]), date.fromisoformat(chk["earliest"])).isoformat())
            if h.part:
                m["part"] = h.part
                return self._readback(m, say)
            m["stage"] = "slot"
            return say(f"The earliest delivery is {day_words(m['day'], 'en')}. Morning, 9 to 1, or evening, 3 to 7?",
                       f"Sabse jaldi delivery {day_words(m['day'], 'hi')} ko ho sakti hai. Subah 9 se 1, ya shaam 3 se 7?")

        if h.angry:
            return say("I'm sorry for the trouble. Tell me what you need and I'll sort it out: booking, status or a complaint?",
                       "Pareshani ke liye maaf kijiye. Batayiye kya chahiye: booking, status ya complaint?")
        return say("Sorry, I didn't catch that. A refill booking, delivery status or a complaint?",
                   "Maaf kijiye, samajh nahi aaya. Cylinder booking, delivery status ya complaint?")

    @staticmethod
    def _readback(m, say):
        m["stage"] = "confirm"
        sub_en = "" if m["subsidy"] else " Your 12 subsidised refills this year are used, so no subsidy will be credited for this one."
        sub_hi = "" if m["subsidy"] else " Is saal ke 12 subsidy wale cylinder ho chuke hain, is par subsidy nahi aayegi."
        return say(f"That's a refill on {day_words(m['day'], 'en')} {_SLOT_EN[m['part']]}, {m['price']} rupees on delivery.{sub_en} Shall I book it?",
                   f"Toh cylinder {day_words(m['day'], 'hi')} ko {_SLOT_HI[m['part']]}, delivery par {m['price']} rupaye.{sub_hi} Book kar doon?")


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
