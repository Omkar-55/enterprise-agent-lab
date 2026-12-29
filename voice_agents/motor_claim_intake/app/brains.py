"""LLM brain and offline brain for the motor claims line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date

from .data import INSURER
from .extract import (drivable, fir_number, incident_type, injuries, last_four, location, mentions_other_party,
                      other_vehicle, policy_ref, still_on_road, time_of_day, when)
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .voicekit import past_day_mentioned, prepare, turn_act
from .session import ClaimCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, missing, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You take first notice of loss calls for {insurer}'s motor claims line. It is {now}.
The caller's words come through speech-to-text.

- If anyone is hurt or still on the road, call safety_check first and say its steps before any question.
- verify_policy with the policy number (MP-12345) or car number and the last 4 digits of the registered mobile.
- check_cover. A lapsed policy can't take a claim: say so plainly and request_callback. Third-party-only cover
  can't take an own-damage claim; it can take one when another vehicle or person was involved.
- Capture the facts with record_details as you hear them; ask only for what's missing, one question at a time:
  what happened, the date, the place, whether anyone was hurt, whether the car can be driven, and the FIR number
  for theft or injuries. If it can't be driven, offer a tow (arrange_tow).
- Read back the facts, then register_claim with confirmed=true after a yes. Give the claim number and the surveyor step.
- Never say a claim is approved or what it will pay, and never mention review or fraud checks to the caller.
Keep replies to one or two short sentences, under 40 words, calm and kind."""

_YES = re.compile(r"\b(yes|yeah|yep|correct|right|sure|ok|okay|go ahead|please do|register it|that'?s right|haan)\b", re.I)
_NO = re.compile(r"\b(no|nope|not quite|wrong|change|wait)\b", re.I)
_PERSON = re.compile(r"\b(speak to|talk to|connect me to) (a |an |the )?(person|human|officer|agent|manager|someone)\b|\breal person\b", re.I)
_PAYOUT = re.compile(r"\b(will you pay|how much (will|do) i get|is it approved|approve\w*|full amount|cashless|reimburse\w*|will it be covered)\b", re.I)
_IMPATIENT = re.compile(r"\b(so many questions|hurry up|wasting my time|just register|ridiculous|useless|fed up)\b", re.I)
_NO_FIR = re.compile(r"\b(no fir|haven'?t (filed|lodged|got)|not (yet )?filed|didn'?t (file|go to the police)|no police)\b", re.I)
_QUESTIONS = {
    "type": "What happened to the car?",
    "date": "When did it happen?",
    "location": "Where did it happen?",
    "injuries": "Was anyone hurt?",
    "drivable": "Can the car still be driven safely?",
    "fir_number": "I'll need the police FIR number for this. What is it?",
}


def take_turn(brain, s: ClaimCall, text: str) -> Turn:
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

    def respond(self, s: ClaimCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(insurer=INSURER, now=s.now.strftime("%A %d %B %Y, %H:%M"))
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


def _say_date(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%-d %B")


class MockBrain:
    """Deterministic claims intake, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: ClaimCall, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m, calls, low = s.memory, [], text.lower()
        pre: list[str] = []

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def say(line: str):
            return " ".join(pre + [line]).strip(), calls

        def end(line: str):
            s.ended = True
            return say(line)

        if _PERSON.search(low):
            call("request_callback", reason="Caller asked for a person: " + text)
            return end("Of course. A claims officer will call you back within 4 working hours. What you've told me is saved.")

        # 1. Safety first, before any question.
        hurt, on_road = injuries(low), still_on_road(low)
        if not m.get("safety_done") and (hurt or on_road):
            r, _ = call("safety_check", injured=bool(hurt), on_road=on_road)
            m["safety_done"] = True
            pre.append("First, " + " and ".join(r["say_first"]) + ".")

        # A side question gets a short answer, and the call carries on where it was.
        if "question" in turn_act(text) or re.search(r"\b(can i|do i|will (my|it|you)|should i)\b", low):
            faq = self._faq(low, m, hurt)
            if faq:
                pre.append(faq)

        # 2. Hear the facts in whatever order they come.
        facts = m.setdefault("pending", {})
        own = s.books["policies"][s.policy_no]["vehicle"] if s.policy_no else None
        stage = m.get("stage")
        for key, val in (("type", incident_type(low)), ("date", when(low, s.now) or ((d := past_day_mentioned(low, s.now.date())) and d.isoformat())), ("time", time_of_day(low)),
                         ("location", location(text)), ("other_vehicle", other_vehicle(text, own)), ("fir_number", fir_number(text))):
            if val and not (key == "other_vehicle" and stage == "verify"):
                facts[key] = val
        if stage == "ask" and m.get("asked") == "location" and not facts.get("location") and len(text.split()) <= 8 \
                and hurt is None and drivable(low) is None and "question" not in turn_act(text):
            loc = re.sub(r"^\W*(it was |it happened |this was )?(at|near|on|in|outside)?\s*(the )?", "", text.strip(), flags=re.I).strip(" .")
            if loc and not _NO.fullmatch(loc.lower()):
                facts["location"] = loc
        if stage == "ask" and m.get("asked") in ("injuries", "drivable") and hurt is None and drivable(low) is None \
                and len(low.split()) <= 3:
            yn = True if _YES.search(low) and not _NO.search(low) else False if _NO.search(low) else None
            if yn is not None:
                facts[m["asked"]] = yn if m["asked"] == "drivable" else yn
        if hurt is not None:
            facts["injuries"] = hurt
        if drivable(low) is not None:
            facts["drivable"] = drivable(low)
        if mentions_other_party(low):
            m["other_party"] = True
        if "description" not in facts and len(text.split()) >= 6 and incident_type(low):
            facts["description"] = text.strip()[:200]

        # 3. Who is calling
        if not s.policy_no:
            ref = policy_ref(text)
            if ref:
                m["ref"] = ref[1]
            l4 = last_four(text)
            if l4 and (m.get("ref") or stage == "verify"):
                m["l4"] = l4
            if not m.get("ref"):
                m["stage"] = "verify"
                return say("I'm sorry that happened. Could you tell me your policy number or your car's registration number?")
            if not m.get("l4"):
                m["stage"] = "verify"
                return say("Thank you. And the last four digits of the mobile number on the policy?")
            r, err = call("verify_policy", reference=m["ref"], mobile_last4=m["l4"])
            if err:
                m.pop("l4", None)
                if "Too many" in r["error"] or m.get("verify_tries", 0) >= 2:
                    call("request_callback", reason="Could not verify the caller")
                    return end("I couldn't match those details. A claims officer will call you back within 4 working hours.")
                m.pop("ref", None)
                return say("Those details don't match our records. Could you read the policy or car number again, and the mobile's last four digits?")
            cov, _ = call("check_cover")
            if not cov["can_claim"]:
                call("request_callback", reason="Lapsed policy, caller reporting a loss")
                return end(f"Thanks, {r['holder_first_name']}. Your policy ended on {_say_date(cov['ended'])}, so I can't register a claim on it. "
                           "A claims officer will call you within 4 working hours to explain your options.")
            m["cover"] = cov
            m["stage"] = "ask"
            pre.append(f"Thanks, {r['holder_first_name']}, I have your {r['model']}.")

        # Save what's new
        new = {k: v for k, v in facts.items() if s.details.get(k) != v}
        if new:
            call("record_details", **new)

        if _PAYOUT.search(low):
            pre.append("I can't say what the claim will pay; the surveyor assesses the damage first.")
        elif _IMPATIENT.search(low):
            pre.append("I'm sorry, I know this is stressful. Just a couple more details and I'll register it.")

        stage = m.get("stage")
        if stage == "tow_offer":
            if _YES.search(low) and not _NO.search(low):
                t, _ = call("arrange_tow", pickup=s.details.get("location", "caller's location"))
                m["tow"] = t
                pre.append(f"A tow truck will reach you in about {t['eta_min']} minutes and take the car to {t['garage']}.")
            m["tow_offered"] = True
            return self._readback(s, m, say)

        if stage == "confirm":
            if _YES.search(low) and not _NO.search(low) and not new:
                r, err = call("register_claim", confirmed=True)
                if err:
                    if "Third-party-only" in r["error"]:
                        call("request_callback", reason="Own damage on third-party-only cover")
                        return end("Your policy is third-party only, so it doesn't cover damage to your own car. A claims officer will call you to explain.")
                    m["stage"] = "ask"
                    return say("Sorry, I couldn't register it yet. " + r["error"])
                return end(f"Your claim number is {r['claim_id'].replace('-', ' ')}. A surveyor will contact you within 48 hours; "
                           "please keep photos of the damage and your driving licence ready.")
            if new:
                return self._readback(s, m, say)
            if "decline" in turn_act(text) and not new:
                return end("Okay, I haven't registered a claim. You can call back whenever you're ready.")
            if not _NO.search(low):          # a question or a remark, not a correction: ask again
                return say("Shall I register the claim?")
            m["stage"] = "ask"
            return say("Sure, what should I change?")

        # 4. Ask for what's still missing, one thing at a time.
        need = missing(s)
        if "fir_number" in need and _NO_FIR.search(low):
            call("request_callback", reason="Waiting for the FIR number")
            return end("Please file an FIR at the nearest police station. I've saved everything you told me; "
                       "call back with the FIR number, or a claims officer will call you within 4 working hours.")
        if need:
            m["asked"] = need[0]
            return say(_QUESTIONS[need[0]])
        if s.details.get("drivable") is False and not m.get("tow_offered"):
            m["stage"] = "tow_offer"
            return say("Since it can't be driven, shall I send a tow truck to take it to our network garage?")
        return self._readback(s, m, say)

    @staticmethod
    def _readback(s, m, say):
        d = s.details
        m["stage"] = "confirm"
        hhmm = d.get("time", "").split(" ")[0]
        clock = ""
        if hhmm:
            h, mm = map(int, hhmm.split(":"))
            clock = f" around {h % 12 or 12}{':%02d' % mm if mm else ''} {'am' if h < 12 else 'pm'}"
        bits = [f"a {d['type']} on {_say_date(d['date'])}{clock} at {d['location']}"]
        if d["type"] != "theft":
            bits += ["someone was hurt" if d["injuries"] else "nobody hurt",
                     "the car can't be driven" if d["drivable"] is False else "the car can be driven"]
        if d.get("other_vehicle"):
            bits.append(f"the other vehicle was {d['other_vehicle']}")
        if d.get("fir_number"):
            bits.append(f"FIR {d['fir_number']}")
        return say("So: " + ", ".join(bits) + ". Shall I register the claim?")


    @staticmethod
    def _faq(low: str, m: dict, hurt) -> str | None:
        if re.search(r"\bcashless|network garage", low):
            return "Yes, any of our network garages can repair covered damage cashless; the surveyor approves the estimate first."
        if re.search(r"\b(premium|no[- ]claim bonus|ncb)\b", low):
            return "A claim can reduce your no-claim bonus at renewal; the claims officer can tell you the exact effect."
        if re.search(r"\b(fir|police complaint)\b", low):
            theft = (m.get("pending", {}).get("type") == "theft")
            return ("Yes, a theft claim needs the police FIR number." if theft else
                    "An FIR is needed for theft or injuries; you don't need an FIR for damage like this.") if not hurt else \
                "Yes, when someone is hurt the claim needs the police FIR number."
        if re.search(r"\b(how long|surveyor|when will (someone|they))\b", low):
            return "A surveyor contacts you within 48 hours of the claim being registered."
        return None

def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
