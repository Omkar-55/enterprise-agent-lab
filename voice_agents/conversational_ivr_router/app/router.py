"""The call-routing policy: when to route, when to ask, when to self-serve, when to give up.

This is the part a product manager actually designs. The classifier only says what it thinks;
the router decides what the caller experiences:
- confident -> route (or finish it in self-service)
- unsure -> one short either/or question with the top two guesses, at most twice
- still unsure -> a person, with everything heard so far ("zero out", never a dead end)
- urgent safety reports -> straight to the emergency field team, even at lower confidence
- "agent!" -> honoured, after one chance to say what it's about so the right team picks up
"""

from __future__ import annotations

import difflib
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Mock network status by PIN code (would be the NOC's outage API).
OUTAGES = {
    "560066": "a fibre cut near Whitefield; engineers expect to restore service by 6 pm today",
    "560102": "planned maintenance in HSR Layout until 4 pm",
}
URGENT_MIN_CONFIDENCE = 0.30
_PROFANITY = re.compile(r"\b(damn|bloody|stupid|f\w*ing|crap|bakwas)\b", re.I)
# "fifth time I'm calling": a repeat caller skips self-service and goes to the team for their issue
_REPEAT_CALLER = re.compile(r"\b((second|third|fourth|fifth|sixth|\d+(st|nd|rd|th)) time|again and again|keep calling|"
                            r"called (so )?many times|calling (since|for) (days|a week))\b", re.I)
_AGENT_WORDS = re.compile(r"\b(connect me( to (someone|a person|an agent))?|talk to (someone|a person|a human|an agent)|"
                          r"real person|human|agent|someone now)\b", re.I)
_SWITCH = re.compile(r"\b(actually|forget (that|it)|instead|just want|rather)\b", re.I)
_LABEL_STOP = {"about", "your", "with", "question", "changing", "problem", "something", "talking", "there"}
_YES = re.compile(r"\b(yes|yeah|yep|working|fixed|better|it works|haan|ok now)\b", re.I)
_NO = re.compile(r"\b(no|nope|still|not|didn'?t|same|nahi)\b", re.I)
_DONE = re.compile(r"\b(done|ok|okay|restarted|it'?s back|back on|on now)\b", re.I)


def load_taxonomy(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "taxonomy.yaml").read_text())


@dataclass
class CallState:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    heard: list[str] = field(default_factory=list)
    clarifications: int = 0
    candidates: list[str] = field(default_factory=list)
    agent_capture_pending: bool = False
    self_serve: str | None = None
    self_serve_step: str | None = None
    intent: str | None = None
    confidence: float = 0.0
    slots: dict = field(default_factory=dict)
    outcome: str | None = None          # contained | routed | zero_out | urgent
    queue: str | None = None
    route_reason: str | None = None
    decisions: list[dict] = field(default_factory=list)
    started: float = field(default_factory=time.time)

    @property
    def ended(self) -> bool:
        return self.outcome is not None

    def handoff(self) -> dict:
        """What the human agent sees on screen when the call lands. Nobody has to ask again."""
        return {"queue": self.queue, "intent": self.intent, "confidence": round(self.confidence, 2),
                "reason": self.route_reason, "caller_said": self.heard, "slots": self.slots,
                "self_service_tried": self.decisions[-1].get("self_serve") if self.decisions else None}


class Router:
    def __init__(self, taxonomy: dict, classifier):
        self.tx = taxonomy
        self.clf = classifier
        self.threshold = taxonomy["confidence_threshold"]
        self.max_clar = taxonomy["max_clarifications"]
        self.vocab = {w for spec in taxonomy["intents"].values() for ex in spec.get("examples", [])
                      for w in re.findall(r"[a-z]+", ex.lower())}

    def clean(self, text: str) -> str:
        """Undo common speech-to-text damage before classifying: split words ('in ternet'),
        near-miss spellings ('wrking', 'munth') and swearing. Unknown words are left alone."""
        t = _PROFANITY.sub(" ", text.lower())
        words = re.findall(r"[a-z]+|\d+", t)
        out, i = [], 0
        while i < len(words):
            if i + 1 < len(words) and (words[i] not in self.vocab or words[i + 1] not in self.vocab) and words[i] + words[i + 1] in self.vocab:
                out.append(words[i] + words[i + 1])
                i += 2
                continue
            w = words[i]
            if len(w) >= 3 and w not in self.vocab and not w.isdigit():
                near = difflib.get_close_matches(w, self.vocab, n=1, cutoff=0.8)
                w = near[0] if near else w
            out.append(w)
            i += 1
        return " ".join(out)
    def greeting(self) -> str:
        return f"Welcome to {self.tx['company']}. This call is recorded. In a few words, what are you calling about?"

    # -- helpers ------------------------------------------------------------------------
    def _label(self, intent: str) -> str:
        return self.tx["intents"][intent]["label"]

    def _route(self, s: CallState, intent: str, reason: str, outcome: str = "routed") -> str:
        s.intent = intent
        s.queue = self.tx["intents"][intent]["queue"] if intent in self.tx["intents"] else "general"
        if s.queue == "none":
            s.queue = "general"
        s.outcome, s.route_reason = outcome, reason
        team = s.queue.replace("_", " ")
        return f"Thanks. I'm connecting you to our {team} team now, and they'll already have what you told me."

    def _log(self, s: CallState, text: str, pred, action: str, **extra):
        s.decisions.append({"heard": text, "intent": pred.intent if pred else None,
                            "confidence": pred.confidence if pred else None,
                            "ranked": pred.ranked if pred else None, "action": action, **extra})

    # -- main entry point ---------------------------------------------------------------
    def handle(self, s: CallState, text: str) -> str:
        if s.ended:
            return "This call has already been transferred."
        s.heard.append(text)
        if s.self_serve:
            if _AGENT_WORDS.search(text) and not re.search(r"\d", text):
                label = self._label(s.intent) if s.intent in self.tx["intents"] else "their issue"
                s.self_serve = None
                return self._route(s, s.intent or "speak_to_agent", f"Asked for a person during self-service ({label})")
            if _SWITCH.search(text):
                pred = self.clf.predict(self.clean(_SWITCH.sub(" ", text)))
                if pred.intent not in {s.intent, "out_of_scope", "speak_to_agent"} and pred.confidence >= self.threshold:
                    s.self_serve = None
                    self._log(s, text, pred, "switched_intent")
                    return self._act_on(s, pred.intent, text)
            return self._self_serve_step(s, text)

        if _REPEAT_CALLER.search(text):
            pred = self.clf.predict(self.clean(_AGENT_WORDS.sub(" ", _REPEAT_CALLER.sub(" ", text))))
            intent = pred.intent if pred.intent not in {"out_of_scope", "speak_to_agent"} and pred.confidence >= 0.4 else "speak_to_agent"
            self._log(s, text, pred, "repeat_caller_route")
            s.slots["repeat_caller"] = True
            self._route(s, intent, f"Repeat caller ({self._label(intent)}); skip self-service, asked for a person")
            return ("I'm sorry you've had to call again. I'm putting you through to a person in our "
                    f"{s.queue.replace('_', ' ')} team now, and they'll see this is a repeat call.")

        # Answer to an either/or question: accept "the first one", "billing", etc. before re-classifying.
        if s.candidates:
            pick = self._match_candidate(s, text)
            if pick:
                s.candidates = []
                pred = type("P", (), {"intent": pick, "confidence": 1.0, "ranked": [(pick, 1.0)]})()
                self._log(s, text, pred, "clarified")
                s.confidence = max(s.confidence, self.threshold)
                return self._act_on(s, pick, text, clarified=True)

        pred = self.clf.predict(self.clean(text))
        s.confidence = pred.confidence

        spec = self.tx["intents"].get(pred.intent, {})
        if spec.get("urgent") and pred.confidence >= URGENT_MIN_CONFIDENCE:
            self._log(s, text, pred, "urgent_route")
            self._route(s, pred.intent, "Safety hazard reported", outcome="urgent")
            return ("Thank you for telling us. If anyone is in immediate danger, please hang up and call 112. "
                    "I'm putting you straight through to our emergency field team.")

        if s.agent_capture_pending:
            s.agent_capture_pending = False
            if pred.intent not in {"speak_to_agent", "out_of_scope"} and pred.confidence >= self.threshold:
                self._log(s, text, pred, "route_after_agent_request")
                return self._route(s, pred.intent, "Caller asked for a person; reason captured")
            self._log(s, text, pred, "route_general_after_agent_request")
            return self._route(s, "speak_to_agent", "Caller asked for a person")

        if pred.intent == "speak_to_agent" and pred.confidence >= self.threshold:
            if s.clarifications or len(s.heard) > 1:  # they've already tried: don't make them work for it
                self._log(s, text, pred, "route_agent_request")
                return self._route(s, "speak_to_agent", "Caller asked for a person")
            s.agent_capture_pending = True
            self._log(s, text, pred, "capture_reason_before_agent")
            return "Sure, I'll get you to someone. So the right team picks up, what's it about?"

        if pred.confidence >= self.threshold and pred.intent != "out_of_scope":
            self._log(s, text, pred, "act")
            return self._act_on(s, pred.intent, text)

        # Not sure enough (or out of scope): clarify, or give up gracefully.
        if s.clarifications >= self.max_clar:
            self._log(s, text, pred, "zero_out")
            return self._route(s, "speak_to_agent", "Could not identify intent after clarifying", outcome="zero_out")
        s.clarifications += 1
        options = [i for i, _ in pred.ranked if i not in {"out_of_scope", "speak_to_agent"}][:2]
        if pred.intent == "out_of_scope" and pred.confidence >= self.threshold or len(options) < 2:
            self._log(s, text, pred, "reprompt")
            return ("I can help with bills and payments, internet problems, plans, moving your connection, "
                    "technician visits or cancelling. Which is it?")
        s.candidates = options
        self._log(s, text, pred, "clarify", options=options)
        return f"Just to check, is it about {self._label(options[0])}, or {self._label(options[1])}?"

    def _match_candidate(self, s: CallState, text: str) -> str | None:
        t = text.lower()
        if re.search(r"\b(first|former|1st)\b", t):
            return s.candidates[0]
        if re.search(r"\b(second|latter|2nd|other one)\b", t):
            return s.candidates[1] if len(s.candidates) > 1 else None
        hits = [c for c in s.candidates
                if any(re.search(rf"\b{w}", t) for w in self._label(c).split() if len(w) > 3 and w not in _LABEL_STOP)]
        return hits[0] if len(hits) == 1 else None

    def _act_on(self, s: CallState, intent: str, text: str, clarified: bool = False) -> str:
        s.intent = intent
        mode = self.tx["intents"][intent].get("self_serve")
        if mode == "outage_check":
            s.self_serve, s.self_serve_step = mode, "ask_pin"
            pin = re.search(r"\b(\d{6})\b", text)
            if pin:
                return self._self_serve_step(s, pin.group(1))
            return "Let me check for outages first. What's the six digit PIN code of the connection address?"
        if mode == "router_reboot":
            s.self_serve, s.self_serve_step = mode, "reboot"
            return ("Let's try a quick fix first. Switch your router off, wait thirty seconds, and switch it back on. "
                    "Tell me when the lights are back.")
        return self._route(s, intent, "Clarified" if clarified else "Confident intent")

    def _self_serve_step(self, s: CallState, text: str) -> str:
        if s.self_serve == "outage_check":
            digits = re.sub(r"\D", "", _spoken_digits(text))
            pin = re.search(r"\d{6}", digits)
            if not pin:
                s.slots["pin_attempts"] = s.slots.get("pin_attempts", 0) + 1
                if s.slots["pin_attempts"] >= 2:
                    s.self_serve = None
                    return self._route(s, "no_internet", "No outage check: PIN not captured")
                return "Sorry, I need the six digit PIN code, like five six zero zero six six."
            s.slots["pin_code"] = pin.group(0)
            outage = OUTAGES.get(pin.group(0))
            s.self_serve = None
            if outage:
                s.outcome, s.route_reason = "contained", f"Known outage at {pin.group(0)}"
                s.decisions.append({"heard": text, "action": "self_serve_contained", "self_serve": "outage_check"})
                return (f"Thanks. There's {outage}. You don't need to stay on the line; we'll text you when it's fixed. "
                        "Sorry for the trouble.")
            s.decisions.append({"heard": text, "action": "self_serve_no_outage", "self_serve": "outage_check"})
            return ("I can't see an outage in your area, so it may be your line. " + self._route(s, "no_internet", "No area outage; line fault likely"))
        if s.self_serve == "router_reboot":
            if s.self_serve_step == "reboot":
                if _DONE.search(text) or _YES.search(text):
                    s.self_serve_step = "check"
                    return "Great. Give it a minute and try a website or video. Is it any better?"
                if _NO.search(text):  # couldn't or wouldn't reboot
                    s.self_serve = None
                    return self._route(s, "slow_internet", "Caller couldn't try a reboot")
                return "No rush. Just tell me when the router lights are back on."
            if s.self_serve_step == "check":
                s.self_serve = None
                if _YES.search(text) and not _NO.search(text):
                    s.outcome, s.route_reason = "contained", "Fixed by router reboot"
                    s.decisions.append({"heard": text, "action": "self_serve_contained", "self_serve": "router_reboot"})
                    return "Glad that sorted it. If it slows down again, just call back. Thanks for calling."
                s.decisions.append({"heard": text, "action": "self_serve_failed", "self_serve": "router_reboot"})
                return self._route(s, "slow_internet", "Reboot didn't fix slow speed")
        s.self_serve = None
        return self._route(s, s.intent or "speak_to_agent", "Self-service ended")


_DIGITS = {"double": "double", "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
           "seven": "7", "eight": "8", "nine": "9"}


def _spoken_digits(text: str) -> str:
    out, words = [], re.findall(r"[a-zA-Z]+|\d+", text.lower())
    for i, w in enumerate(words):
        if w == "double" and i + 1 < len(words):  # "double zero" -> 00
            out.append(_DIGITS.get(words[i + 1], words[i + 1]))
            continue
        out.append(_DIGITS.get(w, w))
    return " ".join(out)
