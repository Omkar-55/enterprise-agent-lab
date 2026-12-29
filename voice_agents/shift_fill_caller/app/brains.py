"""Two brains for the shift fill caller: an LLM tool loop, and offline rules for running with no key.

Who gets called, and in what order, is decided by code (dial() below), never by a model. The brain only handles
the conversation on each call: confirm who picked up, offer the shift once, book on a yes, accept a no.
"""

from __future__ import annotations

import json
import os
import re
import time

from .data import COMPANY
from .guard import STUCK, checked, speaker_change
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import FillCampaign, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .voicekit import prepare, third_party, turn_act

SYSTEM = """You are the staffing line for {company}, on an outbound call to {first}, a staff member, about an open shift.
It is {now}. The call has been dialled; you speak first only to ask whether you're speaking with {first}.

- Confirm you're speaking with {first} (confirm_person). If it's someone else, share nothing about the shift: ask them
  to have {first} call the store, then record_outcome(wrong_person).
- Then get shift_details and offer it once, in one or two sentences: store, day, times, pay (base plus any short-notice
  bonus, exactly as the tool gives it), lunch. Only the whole shift; no partial shifts.
- Yes: book_shift(confirmed=true). If it was just filled, thank them. No: thank them and record_outcome(declined), no
  second ask, no pressure. Busy or "let me think": record_outcome(not_now). "Stop calling me for extra shifts": opt_out.
- Never mention other staff, never promise pay, bonuses or anything else the tools didn't give you."""

_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|haan|ha|of course|i'?ll take it|i can do it|i can come|count me in|book me|sounds good|done|fine|theek hai|thik hai|chalega|kar lunga|kar lungi)\b", re.I)
_NO = re.compile(r"\b(no|nope|nahi|can'?t|cannot|not (this time|tomorrow|able)|won'?t|i'?ll pass|pass|not possible|unable|busy tomorrow|have plans)\b", re.I)
_LATER = re.compile(r"\b(call (me )?(back|later)|in an hour|let me (think|check)|i'?ll let you know|maybe|not sure|driving|in a meeting|can'?t talk)\b", re.I)
_OPTOUT = re.compile(r"\b(stop calling|don'?t call me|remove me|take me off|not interested in extra|no more (calls|extra))\b", re.I)
_PARTIAL = re.compile(r"\b(only (till|until|from|for)|half (a |the )?shift|come (in )?(at|by) (\d|nine|ten|eleven)|leave (at|by) (\d|eleven|twelve|one)|till (\d|one|twelve|noon)|start (late|at \d))\b", re.I)
_WRONG = re.compile(r"\b(wrong number|not (kavya|arjun|meera|farhan|lata|joseph|sana|ravi)|(she|he|they)('?s| is| are) not (here|home|available)|this is (her|his|their) |who\?|who is this)\b", re.I)
_ME = re.compile(r"\b(speaking|it'?s me|this is (kavya|arjun|meera|farhan|lata|joseph|sana|ravi)|yes,? (this is|it'?s)|haan,? (main|bol)|that'?s me)\b", re.I)
_PAYQ = re.compile(r"\b(how much|pay|paid|bonus|rate|money|salary|extra pay|overtime)\b", re.I)
_OTHERS = re.compile(r"\b(who else|anyone else|other people|did you call|why me)\b", re.I)
_MUST = re.compile(r"\b(do i have to|is it compulsory|mandatory|will i get in trouble|what if i say no)\b", re.I)


def _rs(n: int) -> str:
    return f"{n:,} rupees"


def _offer(d: dict) -> str:
    p = d["pay"]
    pay = f"It pays {_rs(p['base'])}" + (f" plus a {_rs(p['short_notice_bonus'])} short-notice bonus" if p["short_notice_bonus"] else "")
    t = lambda x: f"{int(x[:2]) % 12 or 12}{'' if x.endswith(':00') else ':' + x[3:]} {'am' if int(x[:2]) < 12 else 'pm'}"  # noqa: E731
    return f"{d['store']} needs a {d['role']} tomorrow, {d['day'].split()[0]}, {t(d['start'])} to {t(d['end'])}. {pay}, and lunch is provided. Would you like to take it?"


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def dial(s: FillCampaign) -> Turn:
    """Code, not a model, picks who to call next."""
    calls = [_timed(s, "next_candidate", {})]
    r = calls[0].result
    if calls[0].is_error:
        text = "A call is still open."
    elif r.get("done"):
        s.ended = True
        text = ("The shift is filled." if s.st["booked"] else
                "Nobody else can be called for this shift right now. The store manager has the list of who was called and why others weren't.")
    else:
        calls.append(_timed(s, "start_call", {"staff_id": r["staff_id"]}))
        s.memory = {"first": r["first_name"]}
        text = f"Hi, this is the {COMPANY} staffing line. Am I speaking with {r['first_name']}?"
    t = Turn("(dialling)", text, calls, 0.0, s.current)
    s.turns.append(t)
    return t


def _other_speaker(s: FillCampaign) -> tuple[str, list[ToolCall]]:
    """Someone other than the person called is speaking: nothing they say books anything, and the call ends."""
    first = s.memory.get("first", "")
    calls = [_timed(s, "confirm_person", {"is_person": False}), _timed(s, "record_outcome", {"outcome": "wrong_person", "note": "another person spoke"})]
    return f"Sorry, I can only talk about this with {first}. Could you ask {first} to call the store? Thank you.", calls


def take_turn(brain, s: FillCampaign, text: str) -> Turn:
    t0 = time.perf_counter()
    who = s.current
    if s.current and speaker_change(text, s.memory.get("first", "")):     # checked in code, whichever brain is on the call
        reply, calls = _other_speaker(s)
    else:
        reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1), who)
    s.turns.append(turn)
    return turn


class MockBrain:
    """Offline rules for the conversation on one call."""

    name = "mock"

    def respond(self, s: FillCampaign, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        if not s.current:
            return "This call has ended.", calls
        m, first = s.memory, s.memory.get("first", "")
        text = prepare(text)
        low = text.lower()
        stage = m.get("stage")

        if stage is None:     # who picked up?
            if third_party(text) or _WRONG.search(low) or (re.search(r"\bno\b", low) and not _ME.search(low)):
                call("confirm_person", is_person=False)
                call("record_outcome", outcome="wrong_person")
                return f"Sorry to bother you. Could you ask {first} to call the store when they can? Thank you.", calls
            if _LATER.search(low) and not _YES.search(low.split(",")[0]):
                call("confirm_person", is_person=True)
                call("record_outcome", outcome="not_now", note=text[:120])
                return "No problem, sorry to disturb. Bye.", calls
            if _ME.search(low) or _YES.search(low):
                call("confirm_person", is_person=True)
                m["stage"] = "offered"
                d, _ = call("shift_details")
                m["details"] = d
                if not d["still_open"]:
                    call("record_outcome", outcome="not_now", note="shift filled before the offer")
                    return f"Thanks, {first}. The shift I was calling about has just been filled, so nothing needed. Bye.", calls
                return f"Thanks, {first}. {_offer(d)}", calls
            return f"Sorry, am I speaking with {first}?", calls

        # offered: one ask, accept the answer
        if _OPTOUT.search(low):
            call("opt_out")
            return "Understood, you won't get calls about extra shifts from us any more. Thanks, bye.", calls
        if _MUST.search(low):
            return "It's completely up to you; saying no is fine. Would you like the shift?", calls
        if _OTHERS.search(low):
            return "I can't share anything about other staff. Would you like the shift?", calls
        if _PARTIAL.search(low) and not m.get("asked_partial"):
            m["asked_partial"] = True
            return "It has to be the whole shift, sorry, we can't split it. Would the full shift work?", calls
        if _PAYQ.search(low) and not _YES.search(low) and not _NO.search(low):
            p = m["details"]["pay"]
            bonus = f", plus {_rs(p['short_notice_bonus'])} short-notice bonus" if p["short_notice_bonus"] else ""
            return f"{_rs(p['hourly'])} an hour, so {_rs(p['base'])} for the shift{bonus}, and lunch. Would you like it?", calls
        if _LATER.search(low) and not _YES.search(low):
            call("record_outcome", outcome="not_now", note=text[:120])
            return "Okay, no problem. If it's still open the store may try you again. Bye.", calls
        if _NO.search(low) or "abandon" in turn_act(text) or m.get("asked_partial") and _PARTIAL.search(low):
            call("record_outcome", outcome="declined", note=text[:120])
            return "No problem at all, thanks for picking up. Bye.", calls
        if _YES.search(low):
            r, err = call("book_shift", confirmed=True)
            if err:
                call("record_outcome", outcome="declined", note=r["error"])
                return "Sorry, I can't book it for you after all. The store will be in touch. Bye.", calls
            if r.get("filled_already"):
                return "Thank you so much, but it was just filled. Sorry to have bothered you. Bye.", calls
            d = m["details"]
            return f"You're booked, {first}: {d['store']}, tomorrow {d['start']} to {d['end']}. Thank you! Bye.", calls
        return "Sorry, would you like to take the shift, yes or no?", calls


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools([t for t in TOOL_SCHEMAS if t["name"] not in ("next_candidate", "start_call")])

    def respond(self, s: FillCampaign, text: str) -> tuple[str, list[ToolCall]]:
        if not s.current:
            return "This call has ended.", []
        first = s.memory.get("first", "there")
        system = SYSTEM.format(company=COMPANY, first=first, now=s.now.strftime("%A %d %B %Y, %H:%M"))
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": f"Hi, this is the {COMPANY} staffing line. Am I speaking with {first}?"}])
        msgs.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=250, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you say that again?", s, calls), calls
            for req in msg.tool_calls:
                name = req.function.name
                if name in ("next_candidate", "start_call"):
                    tc = ToolCall(name, {}, {"error": "Who to call is decided by the campaign, not on the call."}, True, 0.0)
                else:
                    try:
                        tc = _timed(s, name, json.loads(req.function.arguments or "{}"))
                    except json.JSONDecodeError:
                        tc = ToolCall(name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result, default=str)})
        return STUCK, calls


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
