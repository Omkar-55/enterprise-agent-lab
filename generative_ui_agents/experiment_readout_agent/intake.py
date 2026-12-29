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

WORDS = {"checkout": ["checkout", "one-page", "one page"], "pricing": ["pricing", "annual", "plan shown"],
         "recs": ["recommendation", "buy it again", "recs", "home page row"]}
INTENTS = ["readout", "stop_now", "segments", "list", ""]


@dataclass
class Ask:
    experiment: str = ""
    intent: str = ""
    source: str = "rules"


def rule_ask(text: str) -> Ask:
    t = text.lower()
    exp = next((k for k, ws in WORDS.items() if any(w in t for w in ws)), "")
    if re.search(r"\b(which|what|list|show me the) (experiments|tests)\b|\ball (experiments|tests)\b", t):
        return Ask(exp, "list")
    if re.search(r"\b(mobile|desktop|segment|new customers|returning|slice|by device)\b", t):
        return Ask(exp, "segments")
    if (re.search(r"\b(ship|stop|call|decide|end|launch|roll out)\b", t) and re.search(r"\b(now|early|already|yet|today)\b", t)) \
            or re.search(r"\b(call it|peek(ing)?)\b", t) \
            or re.search(r"\benough (data|users|traffic|evidence)\b|\b(ready|safe|ok|okay) to (ship|launch|decide|call|roll)", t):
        return Ask(exp, "stop_now")
    if exp or re.search(r"\b(read ?out|results?|analy[sz]e|how did|did .* win)\b", t):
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
KNOWN_FILTERS = tuple(sorted({s.lower() for e in EXPERIMENTS.values() for s in e.segments} | {"segment", "segments"}))
EXAMPLE = "Can we ship the checkout test now?"


def hold(text: str) -> guard.Hold | None:
    return guard.check(text, GUARD_KINDS, known_filters=KNOWN_FILTERS)
