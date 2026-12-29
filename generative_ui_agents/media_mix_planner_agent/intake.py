"""Read a campaign brief ("₹50 lakh for the Diwali launch, goal is trial, 6 weeks").

The budget must be a number the brief actually contains, so a model can't
invent one. Goal and weeks are checked against what the planner supports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM


@dataclass
class Brief:
    budget: float | None = None  # ₹
    goal: str = "trial"
    weeks: int | None = None
    product: str = ""
    source: str = "rules"
    dropped: tuple = ()


def _amount(text: str) -> float | None:
    t = text.lower().replace(",", "")
    if (m := re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(crore|cr)\b", t)):
        return float(m.group(1)) * 1e7
    if (m := re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(lakh|lakhs|lac|l)\b", t)):
        return float(m.group(1)) * 1e5
    if (m := re.search(r"(?:₹|rs\.?|inr)\s*(\d{5,})", t)):
        return float(m.group(1))
    return None


def rule_brief(text: str) -> Brief:
    t = text.lower()
    b = Brief(budget=_amount(text))
    if re.search(r"\b(reach|awareness|people see|eyeballs)\b", t):
        b.goal = "reach"
    if re.search(r"\b(trial|first purchase|try|conversions?|sales)\b", t):
        b.goal = "trial"
    if (m := re.search(r"(\d+)\s*weeks?", t)):
        b.weeks = int(m.group(1))
    if (m := re.search(r"launch of (?:our |the )?([a-z][a-z\s-]{2,30}?)(?: in| for| with|,|\.)", t)):
        b.product = m.group(1).strip()
    return b


SCHEMA = {
    "type": "object",
    "properties": {
        "budget_text": {"type": "string", "description": "the budget exactly as written, e.g. '50 lakh'"},
        "goal": {"type": "string", "enum": ["trial", "reach"]},
        "weeks": {"type": ["integer", "null"]},
        "product": {"type": "string"},
    },
    "required": ["budget_text", "goal", "weeks", "product"],
    "additionalProperties": False,
}


def llm_brief(llm: LLM, text: str) -> Brief:
    system = ("Read a marketing campaign brief. Copy the budget exactly as written (budget_text). goal is 'trial' if "
              "they want people to buy or try, 'reach' if they want people to see it. Use null or empty if not stated.")
    raw = llm.complete_json(system, text, SCHEMA)
    dropped = []
    bt = str(raw.get("budget_text") or "")
    budget = _amount(bt) if bt and bt.lower() in text.lower() else None
    if bt and budget is None:
        dropped.append("budget")
    weeks = raw.get("weeks") if isinstance(raw.get("weeks"), int) and str(raw.get("weeks")) in text else None
    product = str(raw.get("product") or "")
    return Brief(budget=budget, goal=raw.get("goal") if raw.get("goal") in ("trial", "reach") else "trial",
                 weeks=weeks, product=product if product.lower() in text.lower() else "", source="model",
                 dropped=tuple(dropped))
