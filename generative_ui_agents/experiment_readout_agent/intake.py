"""Read what the person asks about an experiment.

  "Read out the checkout test"            -> experiment checkout, intent readout
  "Can we ship the recommendations now?"  -> experiment recs, intent stop_now
  "Is it better on mobile?"               -> intent segments
A model may read other wordings; it can only pick from these experiments and intents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM
from a2ui_kit import guard

from stats import EXPERIMENTS

WORDS = {"checkout": ["checkout", "check-out", "one-page", "one page"],
         "pricing": ["pricing", "annual", "plan shown", "price test"],
         "recs": ["recommendation", "buy it again", "buy-it-again", "recs", "home page row", "home-page row", "home row",
                  "reorder row", "reorder"]}
INTENTS = ["readout", "stop_now", "segments", "list", ""]


@dataclass
class Ask:
    experiment: str = ""
    intent: str = ""
    source: str = "rules"


def rule_ask(text: str) -> Ask:
    t = text.lower()
    exp = next((k for k, ws in WORDS.items() if any(w in t for w in ws)), "")
    if re.search(r"\b(which|what|list|show)( me)?( the| all| our)?( a/b| ab)? (experiments|tests)\b|\ball (experiments|tests)\b", t):
        return Ask(exp, "list")
    if re.search(r"\b(mobile|desktop|segments?|new customers|first[- ]time|new (buyers|shoppers|users)|returning|"
                 r"repeat (customers|buyers|shoppers)|slice|by device|android|ios|iphone)\b", t):
        return Ask(exp, "segments")
    if (re.search(r"\b(ship|stop|stopp?(ed|ing)|call|decide|end|ended|ending|launch|roll out|wrap( it)? up|flip it on|"
                  r"turn it on|go with it)\b", t)
            and re.search(r"\b(now|early|already|yet|today|this week|after (a|one|two|\d+) (days?|weeks?)|for everyone|"
                          r"before (the test|it) (finishes|ends|is done))\b", t)) \
            or re.search(r"\b(call it|peek(ing)?|go with it|planned sample|sample size)\b", t) \
            or re.search(r"\bon for everyone\b.*\bbefore\b|\bbefore the test (finishes|ends|is done)\b", t) \
            or re.search(r"\benough (data|users|traffic|evidence)\b|\b(ready|safe|ok|okay) to (ship|launch|decide|call|roll)", t):
        return Ask(exp, "stop_now")
    if exp or re.search(r"\b(read ?out|results?|analy[sz]e|how did|did .* win|verdict|where did we land|write[- ]?up|"
                        r"summari[sz]e)\b", t):
        return Ask(exp, "readout")
    return Ask()


SCHEMA = {"type": "object", "properties": {"experiment": {"type": "string", "enum": [*EXPERIMENTS, ""]},
                                           "intent": {"type": "string", "enum": INTENTS}},
          "required": ["experiment", "intent"], "additionalProperties": False}


def llm_ask(llm: LLM, text: str) -> Ask:
    system = ("A product manager asks about A/B tests. Experiments: checkout = one-page checkout; pricing = annual plan "
              "shown first; recs = 'buy it again' row on the home page. Intents: readout, stop_now (can we decide "
              "early), segments (a slice such as mobile), list, or empty.")
    raw = llm.complete_json(system, text, SCHEMA)
    exp = raw.get("experiment") if raw.get("experiment") in EXPERIMENTS else ""
    intent = raw.get("intent") if raw.get("intent") in INTENTS else ""
    return Ask(exp, intent, "model")

# Words that change the question ("excluding bots", "iOS only", "what would happen if", "shouldn't"): ask
# instead of answering a different question. Filters it knows are the checkout test's segments.
GUARD_KINDS = ("negation", "exception", "hypothetical", "filter")
KNOWN_FILTERS = tuple(sorted({s.lower() for e in EXPERIMENTS.values() for s in e.segments} | {
    "segment", "segments", "first-time", "first time", "new buyers", "new shoppers", "repeat customers",
    "repeat buyers", "returning shoppers", "returning customers"}))
EXAMPLE = "Can we ship the checkout test now?"
# "ship or not" asks for the readout; it isn't a negation of anything.
ALLOW = (r"\bor not\b",)
# A place or a group the data has no slice for ("in Mumbai", "for users in Pune"): ask, don't answer the whole test.
NOT_PLACES = {"the", "a", "an", "our", "my", "friday", "monday", "tuesday", "wednesday", "thursday", "saturday", "sunday",
              "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december", "q1", "q2", "q3", "q4", "ceo", "leadership", "everyone"}


def hold(text: str, intent: str = "") -> guard.Hold | None:
    """Words that change the question. For "can we stop early?", a negation or a what-if asks the same thing
    ("we can't call it yet, can we?", "what if we ended it today?"), so only exceptions and filters count there."""
    kinds = ("exception", "filter") if intent == "stop_now" else GUARD_KINDS
    h = guard.check(text, kinds, allow=ALLOW, known_filters=KNOWN_FILTERS)
    if h:
        return h
    for m in re.finditer(r"\b(?:in|from|among|across)\s+([A-Z][a-z]+)", text):
        if m.group(1).lower() not in NOT_PLACES and not any(m.group(1).lower() in w for ws in WORDS.values() for w in ws):
            return guard.Hold("filter", m.group(0))
    return None
