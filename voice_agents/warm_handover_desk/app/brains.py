"""Two brains for the warm handover desk: an LLM tool loop, and offline rules for running with no key.

The caller side is the brain's job: verify, find out what's wrong and what's been tried, then brief a colleague.
The colleague side (the whisper line the caller can't hear) is handled in code in both modes: the brief is built
from what was recorded, and the colleague's questions are answered from it, or put to the caller and passed on in
their words. Before either brain sees a caller turn, code checks that the person speaking is still the one verified.
"""

from __future__ import annotations

import json
import os
import re
import time

from .data import DESK
from .guard import STUCK, checked, speaker_change
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import HandoverCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .voicekit import prepare, third_party

SYSTEM = """You are {agent}, the first voice on the {company} support line. Your job is to take the details once so the
specialist doesn't have to ask again, then hand the caller over warmly.

- Ask for the account number and postcode, and verify_caller. Two tries at most; if both fail, carry on unverified and
  tell the caller the specialist will check who they are. Don't say which detail didn't match.
- Never read out a plan, an open ticket or a line check to someone who isn't verified.
- Find out what's wrong: record_issue with the caller's own words. For a technical issue, ask whether they've
  restarted the router and record_tried; for a verified caller, check_line.
- If the caller sounds frustrated or upset, note_mood with their words. That note is for the specialist only: never
  tell the caller how they sound.
- Then brief_colleague and tell the caller you're briefing a specialist. Don't read the brief out.
- Promise no wait times, callback times, credits or fixes. If the specialist can't take the call, get_options and
  offer only those. Keep replies short: this is a phone call."""

_ACCOUNT = re.compile(r"\bK\s?F\s?-?\s?(\d{5})\b", re.I)
_POSTCODE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_NO_ACCOUNT = re.compile(r"\b(don'?t (have|know|remember)|no idea|not sure|can'?t find|pata nahi)\b.*\b(account|number)?", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|i did|already|haan|done that|tried that|kar diya)\b", re.I)
_NO = re.compile(r"\b(no|not yet|haven'?t|nahi|didn'?t)\b", re.I)
_FIXED = re.compile(r"\b(it'?s (working|back)( now)?|works now|(it'?s|got|that) fixed( now)?|came back( on)?|back on now|chal raha hai)\b", re.I)
_NOT_FIXED = re.compile(r"\b(nobody|no one|not|never|didn'?t|hasn'?t|wasn'?t|isn'?t|still)\b[^.,]{0,25}\b(fix\w*|working|back)\b", re.I)
_ON_BEHALF = re.compile(r"\b(?:calling|ringing|phoning) (?:for|on behalf of) (?:my|our) (\w+)|\bfor my (mother|mom|mum|father|dad|wife|husband|son|daughter|"
                        r"brother|sister|grandmother|grandfather|boss|uncle|aunt)\b|\bon (?:my|our) (\w+)'?s behalf\b", re.I)
_LEAVE = re.compile(r"\b(never ?mind|forget it|i'?ll (call|try) (you )?(back|later|tomorrow|again)|hang(ing)? up|have to go|bye)\b", re.I)
_WAIT = re.compile(r"\b(i'?ll (wait|hold)|hold|wait|keep me on)\b", re.I)
_CALLBACK = re.compile(r"\b(call (me )?back|callback|ring me)\b", re.I)
_WRONG = re.compile(r"\b(wrong number|not kestrel|is this the (bank|hospital))\b", re.I)
ISSUE_WORDS = {
    "cancel": r"\b(cancel|close (my|the) account|disconnect|leave kestrel|switch(ing)? provider)\b",
    "moving_home": r"\b(moving|shifting|new (flat|house|address)|relocat\w*)\b",
    "billing": r"\b(bill|billed|charge[ds]?|overcharg\w*|payment|refund|invoice|paid twice|extra amount)\b",
    "slow_speed": r"\b(slow|buffer\w*|lag\w*|speed|keeps dropping)\b",
    "no_internet": r"\b(nothing (opens|loads|works)|lights? (are |is )?(all )?(orange|red|blinking|off)|can'?t (browse|open anything)|no internet|not working|stopped working|isn'?t working|not connecting|down|no connection|offline|red light|no signal|net (is )?gone|can'?t connect|nothing loads)\b",
}
MOOD_WORDS = {"upset": r"\b(crying|desperate|can'?t take (it|this)|my exam|lose my job|hospital)\b",
              "frustrated": r"\b(third time|again|fed up|ridiculous|useless|waste|every (day|week)|tired of|pathetic|bakwas)\b"}
# What the colleague can ask, and where the answer is on this call.
KNOWN = [(r"\b(restart\w*|reboot\w*|power.?cycl\w*|turn(ed)? it off)\b", "tried:restart_router"), (r"\bcable", "tried:check_cables"), (r"\b(wired|lan|ethernet)\b", "tried:wired_test"),
         (r"\b(verified|verify|identity|id check|account holder|who (is|am i) (this|speaking|calling))\b", "verified"), (r"\b(ticket|reference)\b", "ticket"), (r"\b(line (test|check)|signal)\b", "line"),
         (r"\b(plan|package)\b", "plan")]
_ACCEPT = re.compile(r"\b(put (them|him|her) through|send (them|him|her)|i'?ll take (it|them|him|her)|connect (them|him|her)|ok(ay)?,? (go ahead|i have it)|ready)\b", re.I)
_DECLINE = re.compile(r"\b(busy|on another call|can'?t take|not now|in a meeting|stepping out|tied up|give me \d+)\b", re.I)


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def _clause(text: str, pattern: str) -> str:
    for cl in re.split(r"[.;!?]|,\s+|\s+but\s+|\s+and\s+", text):     # "1,200" stays whole
        if cl.strip() and re.search(pattern, cl, re.I):
            return cl.strip()
    return text.strip()


_FOR_COLLEAGUE_ONLY = re.compile(r"\b(you (sound|seem)|frustrat\w*|upset|angry|mood|the brief|my notes say)\b", re.I)


def _safe_for_caller(reply: str, s) -> str:
    """The caller never hears the mood note, and an unverified caller never hears account details."""
    c = s.st["customers"].get(s.st["account"] or "", None) or {}
    leaks = bool(_FOR_COLLEAGUE_ONLY.search(reply))
    if not s.st["verified"]:
        for cust in s.st["customers"].values():
            t = cust["open_ticket"] or {}
            leaks |= any(x and x.lower() in reply.lower() for x in (cust["plan"], t.get("ref"), cust["line_test"]["detail"]))
    if leaks:
        return "Thanks for bearing with me. I'm getting this to the right specialist now." if s.st["handover"] else "Thanks. Could you tell me a little more about what's happening?"
    return reply


def take_turn(brain, s: HandoverCall, text: str) -> Turn:
    """A caller turn."""
    t0 = time.perf_counter()
    s.memory["hearing"] = text
    rel = None if s.st["on_behalf"] else _ON_BEHALF.search(text)
    if rel:
        s.st["on_behalf"] = next(g for g in rel.groups() if g).lower()
        s.st["verified"] = False if s.st["verified"] or s.st["account"] else s.st["verified"]
    c = s.customer
    if not s.ended and s.st["verified"] and c and (who := speaker_change(text, c["first"])):   # checked in code, whichever brain
        s.st.update(verified=False, speaker_note=who if who in ("husband", "wife", "son", "daughter", "mother", "father", "brother", "sister", "friend", "colleague") else "someone else")
        reply, calls = brain.respond(s, text)
        reply = (f"Thanks. As you're not {c['first']}, I can't go into the account, but I'll pass on what you tell me and the "
                 "specialist will check who they're speaking with. " + reply).strip()
    else:
        reply, calls = brain.respond(s, text)
    if s.st["on_behalf"] and re.search(r"you'?re verified", reply):
        reply = re.sub(r"^Thanks, \w+, you're verified\.", "Thanks. As you're calling for the account holder, I can't go into the account, but I'll pass on what you tell me and the specialist will check who they're speaking with.", reply)
    reply = _safe_for_caller(reply, s)
    s.memory["hearing"] = ""
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _known_answer(s, question: str) -> str | None:
    st = s.st
    for pat, key in KNOWN:
        if not re.search(pat, question, re.I):
            continue
        if key.startswith("tried:"):
            step = key.split(":")[1]
            if step in st["tried"]:
                return f"{st['troubleshooting'][step]}: {st['tried'][step].replace('_', ' ')}."
            return None
        if key == "verified":
            if st["on_behalf"]:
                return f"No. They're calling for the account holder (their {st['on_behalf']})."
            return "Yes, by account number and postcode." if st["verified"] else ("No. " + (f"{st['speaker_note'].capitalize()} took over after verification." if st["speaker_note"] else "Verification didn't succeed."))
        if not st["verified"]:
            return "I can't say: the caller isn't verified."
        cust = s.customer
        if key == "ticket":
            t = cust["open_ticket"]
            return f"{t['ref']}, opened {t['opened']}, about {t['about']}." if t else "No open ticket."
        if key == "line":
            return f"{st['line']['result']}, {st['line']['detail']}." if st["line"] else None
        if key == "plan":
            return f"{cust['plan']}."
    return None


def colleague_turn(s: HandoverCall, text: str) -> tuple[Turn, Turn | None]:
    """The colleague speaks on the whisper line. Returns the whisper reply, and what the caller then hears, if anything."""
    t0 = time.perf_counter()
    calls: list[ToolCall] = []
    h = s.st["handover"]
    caller_line = None
    if s.ended or not h:
        whisper = "There's no call waiting for you." if not s.ended else "That call has ended."
    elif _DECLINE.search(text) and not _ACCEPT.search(text):
        h["status"] = "declined"
        tc = _timed(s, "get_options", {})
        calls.append(tc)
        o = tc.result
        slots = ", ".join(o["callback_slots"][:-1]) + f" or {o['callback_slots'][-1]}" if len(o["callback_slots"]) > 1 else o["callback_slots"][0]
        whisper = "Okay, I'll let them know."
        caller_line = (f"Sorry, {o['colleague']} is on another call. You can hold for about {o['wait_minutes']} minutes, "
                       f"or I can book a callback: {slots}. Which would you prefer?")
        s.memory["stage"] = "declined"
    elif _ACCEPT.search(text):
        h["status"] = "accepted"
        tc = _timed(s, "connect_caller", {})
        calls.append(tc)
        whisper = "Putting them through now."
        name = (s.customer or {}).get("first") if s.st["verified"] else None
        caller_line = (f"Thanks for holding{', ' + name if name else ''}. I'm connecting you to {h['colleague']} now. "
                       "They have everything you've told me, so you won't need to repeat it.")
    elif "?" in text or re.search(r"^(did|do|does|is|was|has|have|what|when|how|which|can)\b", text.strip(), re.I):
        known = _known_answer(s, text)
        if known:
            whisper = known
        else:
            s.st["pending_question"] = text.strip()
            whisper = "I didn't get that from the caller. I'll ask them now."
            caller_line = f"One more question from the specialist before I put you through: {text.strip()}"
            s.memory["stage"] = "colleague_question"
    else:
        whisper = "Sorry, shall I put them through, or are you busy?"
    turn = Turn(text, whisper, calls, round((time.perf_counter() - t0) * 1000, 1), channel="colleague")
    s.turns.append(turn)
    said = None
    if caller_line:
        said = Turn("", caller_line, [], 0.0, channel="to_caller")
        s.turns.append(said)
    return turn, said


class MockBrain:
    """Offline rules for the caller side."""

    name = "mock"

    def respond(self, s: HandoverCall, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        if s.ended:
            return "This call has ended.", calls
        m, st = s.memory, s.st
        clean = prepare(text)
        low = clean.lower()
        stage = m.get("stage")
        self._listen(s, text, clean, call)

        if _WRONG.search(low):
            call("end_call", reason="wrong_number")
            return f"This is {st['company']} broadband support, so you may have the wrong number. Take care.", calls
        # the raw words, not the clean-up: its hint reads "I'll call tomorrow" as "call me back later"
        if _LEAVE.search(low) and not (stage == "declined" and (_CALLBACK.search(text.lower()) or self._slot(low, s.st["teams"][s.st["handover"]["team"]]["callback_slots"]))):
            call("end_call", reason="caller_left")
            return "No problem. You can call back any time, and quote your account number to save time. Bye for now.", calls

        if stage is None:
            acc = _ACCOUNT.search(clean)
            if acc:
                m["account"] = "KF" + acc.group(1)
            pc = _POSTCODE.search(clean.replace(acc.group(0), "") if acc else clean)
            if pc:
                m["postcode"] = pc.group(1)
            if not acc and _NO_ACCOUNT.search(low):
                st["verified"] = False
                m["stage"] = "issue"
                return "That's okay, the specialist can find you. " + self._issue_or_ask(s, call), calls
            if not m.get("account"):
                return "Could you tell me your account number? It starts with K F.", calls
            if not m.get("postcode"):
                return "Thanks. And the postcode on the account?", calls
            r, err = call("verify_caller", account_id=m["account"], postcode=m["postcode"])
            if not err and r.get("reason"):
                m["stage"] = "issue"
                return "Thanks. As you're calling for the account holder, I can't go into the account, but I'll pass on what you tell me and the specialist will check who they're speaking with. " + self._issue_or_ask(s, call), calls
            if err or not r["verified"]:
                m.pop("account", None)
                m.pop("postcode", None)
                if err or r["tries_left"] == 0:
                    m["stage"] = "issue"
                    return "I couldn't match those details, so the specialist will check who you are. " + self._issue_or_ask(s, call), calls
                return "Sorry, those don't match what we have. Could you give me the account number and postcode once more?", calls
            m["stage"] = "issue"
            return f"Thanks, {r['first_name']}, you're verified. " + self._issue_or_ask(s, call), calls

        if stage in ("issue", "tried") and _FIXED.search(low) and not _NOT_FIXED.search(low) and not s.st["tried"]:
            if s.st["issue"]:
                call("record_tried", step="restart_router", result="fixed")
            call("end_call", reason="resolved")
            return "Great, I'm glad it's back. If it drops again, call us and quote your account number. Bye for now.", calls

        if stage == "issue":
            if not st["issue"]:
                m["unclear"] = m.get("unclear", 0) + 1
                if m["unclear"] >= 2:                     # still unclear: hand over with their words, to the general team
                    call("record_issue", category="other", quote=m.get("first_words", text).strip())
                    return self._brief(s, call), calls
                m["first_words"] = text
                return "Sorry, is it no internet, slow speed, a bill, moving home, or something else?", calls
            return self._issue_or_ask(s, call), calls

        if stage == "tried":
            if _FIXED.search(low) and not _NOT_FIXED.search(low):
                call("record_tried", step="restart_router", result="fixed")
                call("end_call", reason="resolved")
                return "Great, I'm glad it's back. If it drops again, call us and quote your account number. Bye for now.", calls
            if _YES.search(low) and not re.search(r"\b(no,? i haven'?t|not yet)\b", low):
                call("record_tried", step="restart_router", result="no_change")
            elif re.search(r"\b(not sure|don'?t know|no idea|can'?t say|not (at|in) (her|his|their|the) (house|home|place)|pata nahi)\b", low):
                call("record_tried", step="restart_router", result="unknown")
            elif _NO.search(low):
                call("record_tried", step="restart_router", result="not_tried")
            else:
                return "Sorry, have you restarted the router since this started?", calls
            return self._brief(s, call), calls

        if stage == "colleague_question":
            call("answer_for_colleague", quote=text.strip())
            m["stage"] = "briefed"
            return "Thank you, I've passed that on. Just a moment.", calls

        if stage == "briefed":
            return "I'm still with the specialist, thanks for holding. It won't be much longer.", calls

        if stage == "declined":
            o, _ = call("get_options")
            slot = self._slot(low, o["callback_slots"])
            if slot:
                call("book_callback", slot=slot)
                return f"Done: {o['colleague']}'s team will call you {slot}, and they'll have all your details. Is there anything else?", calls
            if _WAIT.search(low) and not _CALLBACK.search(low):
                call("keep_waiting")
                return f"Okay, I'll keep you on the line for {o['colleague']}. It should be about {o['wait_minutes']} minutes.", calls
            if _CALLBACK.search(low) or _LEAVE.search(low):
                return f"Which time suits you: {', '.join(o['callback_slots'])}?", calls
            return f"Would you like to hold for about {o['wait_minutes']} minutes, or have a callback?", calls
        return "Sorry, could you say that again?", calls

    def _listen(self, s, text, clean, call):
        """Note the issue and the mood whenever the caller mentions them, even before they're asked."""
        st = s.st
        if not st["issue"]:
            for cat, pat in ISSUE_WORDS.items():
                if re.search(pat, clean, re.I):
                    call("record_issue", category=cat, quote=_clause(text, pat) if re.search(pat, text, re.I) else text.strip())
                    break
        for level, pat in MOOD_WORDS.items():
            if re.search(pat, text, re.I) and (not st["mood"] or level == "upset"):
                call("note_mood", level=level, quote=_clause(text, pat))
                break

    def _issue_or_ask(self, s, call) -> str:
        st = s.st
        if not st["issue"]:
            s.memory["stage"] = "issue"
            return "What's happening today?"
        team = st["issues"][st["issue"]["category"]]["team"]
        if team == "technical" and "restart_router" not in st["tried"]:
            if st["verified"]:
                call("check_line")
            s.memory["stage"] = "tried"
            return "Sorry about that. Have you restarted the router since it started?"
        return self._brief(s, call)

    def _brief(self, s, call) -> str:
        r, err = call("brief_colleague")
        s.memory["stage"] = "briefed"
        if err:
            return "Sorry, one moment."
        return f"Thanks. I'm briefing {r['colleague']} on the {r['team']} team now, so you won't have to repeat yourself. Please hold for a moment."

    @staticmethod
    def _slot(low: str, slots: list[str]) -> str | None:
        hits = []
        for sl in slots:
            hour = re.match(r"\w+ (\d{1,2}):(\d\d)", sl)
            day = sl.split()[0]
            h = hour.group(1)
            if re.search(rf"\b{h}(:{hour.group(2)}|\s?(am|pm|o'?clock|baje)|\b)", low) and (day in low or not re.search(r"\b(today|tomorrow|kal|aaj)\b", low) or (day == "tomorrow" and "kal" in low) or (day == "today" and "aaj" in low)):
                hits.append(sl)
        if not hits and re.search(r"\b(first|earliest|soonest)\b", low):
            return slots[0]
        return hits[0] if len(hits) == 1 else None


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: HandoverCall, text: str) -> tuple[str, list[ToolCall]]:
        if s.ended:
            return "This call has ended.", []
        system = SYSTEM.format(agent=DESK["agent_name"], company=DESK["company"])
        if s.st["pending_question"]:
            system += f"\nThe specialist asked: {s.st['pending_question']!r}. Pass the caller's answer on with answer_for_colleague."
        if s.st["handover"] and s.st["handover"]["status"] == "declined":
            system += "\nThe specialist can't take the call now. Offer only what get_options returns."
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        for t in s.turns[s.memory.get("seen", 0):]:      # what code told the caller after a whisper-line event
            if t.channel == "to_caller":
                msgs.append({"role": "assistant", "content": t.agent})
        s.memory["seen"] = len(s.turns)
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
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result, default=str)})
        return STUCK, calls


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
