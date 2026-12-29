"""The narrative for a suspicious activity report draft.

Rules write a plain factual narrative from the case. A model can write a
more readable one, but every number in it must appear in the case facts and
it must name the customer, or the rule narrative is used. A report to a
regulator can't contain an amount or a count nobody recorded.
"""

from __future__ import annotations

import re

from a2ui_kit.llm import LLM, LLMError
from fraud import Alert, facts, inr

SCHEMA = {"type": "object", "properties": {"narrative": {"type": "string"}}, "required": ["narrative"],
          "additionalProperties": False}


def rule_narrative(a: Alert) -> str:
    ins = [t for t in a.txns if t.kind == "upi_in"]
    outs = [t for t in a.txns if t.kind == "upi_out"]
    parts = [f"{a.customer} holds an account opened {a.account_age_days} days ago with a usual payment size of "
             f"{inr(a.avg_txn)}."]
    for t in ins:
        parts.append(f"At {t.time} the account received credits from {t.counterparty} ({t.note}).")
    for t in outs:
        parts.append(f"At {t.time} it sent {inr(t.amount)} to {t.counterparty} ({t.note.lower()}).")
    parts.append("The pattern of many small credits from different senders followed quickly by one large payment "
                 "out is consistent with a pass-through (mule) account.")
    return " ".join(parts)


def _numbers(s: str) -> set[str]:
    return {re.sub(r",", "", n) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}


def grounded(text: str, a: Alert) -> bool:
    allowed = _numbers(facts(a))
    return a.customer.split(" (")[0] in text and _numbers(text) <= allowed


def narrative(llm: LLM, a: Alert) -> tuple[str, str]:
    """(text, source)."""
    if llm.is_mock:
        return rule_narrative(a), "rules (mock mode)"
    system = ("Write a factual, neutral narrative (4 to 6 sentences) for a suspicious activity report from the case "
              "facts. Use only the facts given; don't guess motives or add numbers. Name the customer.")
    try:
        out = llm.complete_json(system, facts(a), SCHEMA)
    except LLMError:
        return rule_narrative(a), "rules (model call failed)"
    text = str(out.get("narrative") or "").strip()
    if text and grounded(text, a):
        return text, "model, every number checked against the case"
    return rule_narrative(a), "rules (model narrative had a number or name not in the case)"
