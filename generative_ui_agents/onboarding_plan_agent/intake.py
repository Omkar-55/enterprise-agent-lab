"""Read who's joining, as what, where and when ("Ananya joins as a software engineer in Pune on 6 Jan").

Role must be one the company has a template for, and the date must be
written in the message, so a model can't pick either on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from a2ui_kit.llm import LLM

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
ROLE_WORDS = {"engineer": "engineer", "developer": "engineer", "sales": "sales", "account executive": "sales",
              "store manager": "store", "store": "store"}


@dataclass
class Joiner:
    name: str = ""
    role: str = ""
    city: str = ""
    start: date | None = None
    source: str = "rules"


def parse_date(text: str, today: date) -> date | None:
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})[a-z]*\b", text) or None
    if m and m.group(2).lower() in MONTHS:
        day, month = int(m.group(1)), MONTHS.index(m.group(2).lower()) + 1
    else:
        m = re.search(r"\b([A-Za-z]{3})[a-z]*\s+(\d{1,2})\b", text)
        if not m or m.group(1).lower() not in MONTHS:
            return None
        day, month = int(m.group(2)), MONTHS.index(m.group(1).lower()) + 1
    year = today.year + (1 if (month, day) < (today.month, today.day) else 0)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def rule_joiner(text: str, today: date) -> Joiner:
    t = text.lower()
    j = Joiner(start=parse_date(text, today))
    if (m := re.match(r"\s*([A-Z][a-z]+)\b", text)):
        j.name = m.group(1)
    j.role = next((v for k, v in ROLE_WORDS.items() if k in t), "")
    if (m := re.search(r"\bin ([A-Z][a-z]+)\b", text)):
        j.city = m.group(1)
    return j


SCHEMA = {"type": "object", "properties": {
    "name": {"type": "string"}, "role": {"type": "string", "enum": ["engineer", "sales", "store", ""]},
    "city": {"type": "string"}, "start_as_written": {"type": "string"}},
    "required": ["name", "role", "city", "start_as_written"], "additionalProperties": False}


def llm_joiner(llm: LLM, text: str, today: date) -> Joiner:
    system = ("A manager tells you about a new hire. Extract their first name, role (engineer, sales or store; empty if "
              "none fits), city, and the start date copied exactly as written.")
    raw = llm.complete_json(system, text, SCHEMA)
    sw = str(raw.get("start_as_written") or "")
    start = parse_date(sw, today) if sw and sw.lower() in text.lower() else None
    keep = lambda v: v if v and str(v).lower() in text.lower() else ""  # noqa: E731
    return Joiner(name=keep(raw.get("name")), role=raw.get("role") if raw.get("role") in ("engineer", "sales", "store") else "",
                  city=keep(raw.get("city")), start=start, source="model")
