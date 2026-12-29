"""Read which request the privacy team means.

  "Open the deletion request"        -> R-1043
  "What did Priya ask for?"          -> R-1042
  "What's due this week?"            -> the list, by deadline
A model may read other wordings; it can only pick from the requests that exist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit import guard
from a2ui_kit.llm import LLM

from privacy import REQUESTS


@dataclass
class Ask:
    request: str = ""
    intent: str = ""   # open | list | ""
    source: str = "rules"


def rule_ask(text: str) -> Ask:
    t = text.lower()
    if m := re.search(r"\br-?\s?(\d{4})\b", t):
        rid = f"R-{m.group(1)}"
        return Ask(rid, "open") if rid in REQUESTS else Ask()
    by_name = [r.id for r in REQUESTS.values() if any(p.lower() in t for p in r.name.split())]
    if len(by_name) == 1:
        return Ask(by_name[0], "open")
    if re.search(r"\b(due|deadline|list|which requests|all requests|queue|overdue)\b", t):
        return Ask("", "list")
    kinds = [r.id for r in REQUESTS.values() if r.kind == "deletion"]
    if re.search(r"\b(delet\w*|erase|erasure|forget)\b", t) and len(kinds) == 1:
        return Ask(kinds[0], "open")
    if re.search(r"\b(unverified|identity|verify)\b", t):
        unv = [r.id for r in REQUESTS.values() if not r.address_matches]
        return Ask(unv[0], "open") if len(unv) == 1 else Ask("", "list")
    return Ask()


SCHEMA = {"type": "object", "properties": {"request": {"type": "string", "enum": [*REQUESTS, ""]},
                                           "intent": {"type": "string", "enum": ["open", "list", ""]}},
          "required": ["request", "intent"], "additionalProperties": False}


def llm_ask(llm: LLM, text: str) -> Ask:
    listing = "; ".join(f"{r.id} = {r.kind} request from {r.name}" for r in REQUESTS.values())
    raw = llm.complete_json("A privacy team asks about data subject requests. Requests: " + listing +
                            ". Intents: open (one request), list (the queue by deadline), or empty.", text, SCHEMA)
    rid = raw.get("request") if raw.get("request") in REQUESTS else ""
    intent = raw.get("intent") if raw.get("intent") in ("open", "list") else ""
    if intent == "open" and not rid:
        intent = ""
    return Ask(rid, intent, "model")


# "Open the request except the analytics" or "what if we deleted the invoices" isn't a plain ask: say so.
GUARD_KINDS = ("exception", "condition", "hypothetical")
EXAMPLE = "Open R-1043"


def hold(text: str) -> guard.Hold | None:
    return guard.check(text, GUARD_KINDS)
