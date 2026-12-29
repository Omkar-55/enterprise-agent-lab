"""Read a manager's message about availability ("Ravi can't work Friday").

Rules handle the common phrasings; a model handles the rest. Either way the
result is checked against the staff list and the days of the week, so a
misread name or day can never change the roster.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from a2ui_kit.llm import LLM
from roster import DAYS, SHIFTS

DAY_WORDS = {d.lower(): d for d in DAYS} | {
    "monday": "Mon", "tuesday": "Tue", "wednesday": "Wed", "thursday": "Thu", "friday": "Fri",
    "saturday": "Sat", "sunday": "Sun", "weekend": "Sat,Sun"}
SHIFT_WORDS = {"morning": "M", "mornings": "M", "evening": "E", "evenings": "E", "late": "E", "early": "M"}
OFF_WORDS = ("can't", "cannot", "can not", "unavailable", "off", "sick", "leave", "away", "not available", "won't")


@dataclass
class Change:
    person: str = ""  # staff id
    days: list[str] = field(default_factory=list)
    shift: str = "*"  # "M", "E" or "*" for the whole day
    available: bool = False  # False = can't work, True = can work again
    source: str = "rules"


def rule_change(text: str, people: dict) -> Change:
    t = text.lower()
    c = Change()
    for pid, p in people.items():
        if re.search(rf"\b{re.escape(p.name.lower())}\b", t):
            c.person = pid
            break
    for word, day in DAY_WORDS.items():
        if re.search(rf"\b{word}\b", t):
            for d in day.split(","):
                if d not in c.days:
                    c.days.append(d)
    c.days.sort(key=DAYS.index)
    for word, s in SHIFT_WORDS.items():
        if re.search(rf"\b{word}\b", t):
            c.shift = s
    c.available = not any(w in t for w in OFF_WORDS) and bool(re.search(r"\b(can|available|back)\b", t))
    return c


SCHEMA = {
    "type": "object",
    "properties": {
        "person": {"type": "string", "description": "first name exactly as in the staff list, or empty"},
        "days": {"type": "array", "items": {"type": "string", "enum": DAYS}},
        "shift": {"type": "string", "enum": ["M", "E", "*"]},
        "available": {"type": "boolean", "description": "true if they CAN work, false if they can't"},
    },
    "required": ["person", "days", "shift", "available"],
    "additionalProperties": False,
}


def llm_change(llm: LLM, text: str, people: dict) -> Change:
    names = ", ".join(p.name for p in people.values())
    system = (f"A store manager says something about a staff member's availability next week. Staff: {names}. "
              f"Days: {', '.join(DAYS)}. Shifts: M = morning 07-15, E = evening 15-23, * = whole day. "
              "Return who, which days, which shift and whether they can or can't work.")
    raw = llm.complete_json(system, text, SCHEMA)
    by_name = {p.name.lower(): pid for pid, p in people.items()}
    c = Change(source="model")
    c.person = by_name.get(str(raw.get("person", "")).strip().lower(), "")
    c.days = sorted({d for d in raw.get("days") or [] if d in DAYS}, key=DAYS.index)
    c.shift = raw.get("shift") if raw.get("shift") in [*SHIFTS, "*"] else "*"
    c.available = bool(raw.get("available"))
    return c
