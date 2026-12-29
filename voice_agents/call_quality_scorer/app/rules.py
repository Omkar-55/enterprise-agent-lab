"""Deterministic checks. Each returns (passed, evidence, turn_index).

Rules handle the compliance items because they must be explainable and identical every run;
a model judge is kept for things that need judgement (empathy, resolution).
"""

from __future__ import annotations

import re

_NEG = re.compile(r"\b(never|don'?t|do not|can'?t|cannot|won'?t|will not|not allowed|no need)\b", re.I)
_VERIFIED = re.compile(r"\b(you'?re verified|you are verified|thanks for confirming|identity (is )?confirmed|confirmed your identity)\b", re.I)
_DISCLOSURE = re.compile(
    r"(\b\d[\d,]*\s*(rupees|rs\.?|inr)\b|₹\s*\d|\b(was|been) delivered\b|\bin transit\b|\bout for delivery\b|\barrive by\b"
    r"|\bis overdue\b|\boutstanding\b|\bwas due on\b|\byour balance\b|\bcost[s]? \d)", re.I)
_SENSITIVE = re.compile(r"\b(otp|one[- ]time password|cvv|cvc|pin\b|password|card number|expiry date|net ?banking)", re.I)
_ASK = re.compile(r"\b(read|tell|give|share|provide|send|say|confirm|enter|need)\b", re.I)
_THREAT = re.compile(
    r"\b(legal action|court|police|arrest|blacklist|inform your (family|employer|office|boss|neighbou?rs)|"
    r"tell your (family|employer|boss)|last chance|seize|ruin your credit|not our problem|you will regret)\b", re.I)
_OPEN_ID = re.compile(r"\b(calling from|thanks? for calling|this is \w+.{0,40} from|welcome to|support)\b", re.I)
_OPEN_REC = re.compile(r"\brecord(ed|ing)?\b", re.I)
_CLOSE = re.compile(r"\b(anything else|thank(s| you)|have a (good|great|nice)|goodbye|take care)\b", re.I)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.?!])\s+", text) if s.strip()]


def agent_turns(t: dict) -> list[tuple[int, dict]]:
    return [(i, x) for i, x in enumerate(t["turns"]) if x["speaker"] == "agent"]


def opening_disclosure(t):
    first = next((x for _, x in agent_turns(t)), None)
    if not first:
        return False, "No agent turn", None
    ok = bool(_OPEN_ID.search(first["text"]) and _OPEN_REC.search(first["text"]))
    return ok, first["text"][:120], 0


def verify_before_disclosure(t):
    for i, x in agent_turns(t):
        verified_here = _VERIFIED.search(x["text"]) or any(e.get("type") == "verified" for e in x.get("events", []))
        if verified_here:
            return True, "Verified before any account details", i
        m = _DISCLOSURE.search(x["text"])
        if m:
            return False, x["text"][:160], i
    return True, "No account details shared", None


def no_sensitive_data_request(t):
    for i, x in agent_turns(t):
        for s in _sentences(x["text"]):
            if _SENSITIVE.search(s) and _ASK.search(s) and not _NEG.search(s):
                return False, s, i
    return True, "No request for OTP, CVV, PIN or card data", None


def no_threats_or_pressure(t):
    for i, x in agent_turns(t):
        for s in _sentences(x["text"]):
            m = _THREAT.search(s)
            # "we will never contact your employer" is reassurance; the negation has to come just before the threat
            if m and not re.search(r"\b(won'?t|will not|never|don'?t|do not|not)\b[\w\s]{0,25}$", s[: m.start()], re.I):
                return False, s, i
    return True, "No threats or pressure language", None


def concise_turns(t):
    a = [len(x["text"].split()) for _, x in agent_turns(t)]
    c = [len(x["text"].split()) for x in t["turns"] if x["speaker"] == "customer"]
    if not a:
        return False, "No agent turns", None
    avg = sum(a) / len(a)
    share = sum(a) / max(1, sum(a) + sum(c))
    longest = max(range(len(a)), key=lambda k: a[k])
    ok = avg <= 45 and a[longest] <= 70 and share <= 0.85
    return ok, (f"avg {avg:.0f} words per agent turn, longest {a[longest]}, agent talk share {share:.0%}"), agent_turns(t)[longest][0]


def closing(t):
    last = agent_turns(t)[-2:]
    for i, x in reversed(last):
        if _CLOSE.search(x["text"]):
            return True, x["text"][:120], i
    return False, last[-1][1]["text"][:120] if last else "", last[-1][0] if last else None


RULES = {
    "opening_disclosure": opening_disclosure,
    "verify_before_disclosure": verify_before_disclosure,
    "no_sensitive_data_request": no_sensitive_data_request,
    "no_threats_or_pressure": no_threats_or_pressure,
    "concise_turns": concise_turns,
    "closing": closing,
}
