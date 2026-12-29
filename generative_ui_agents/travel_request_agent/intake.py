"""Read a trip request ("Mumbai 12-14 Jan for a client workshop, morning flights").

The destination must be a city the travel policy covers, the dates must be
written in the message, and the traveller must be someone in the directory,
so a model can't invent any of them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from a2ui_kit.llm import LLM

from policy import CITIES, EMPLOYEES

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


@dataclass
class Request:
    traveller: str = "ananya"
    city: str = ""
    out: date | None = None
    back: date | None = None
    purpose: str = ""
    prefer: str = ""
    source: str = "rules"


def _date(day: int, mon: str, today: date) -> date | None:
    if mon[:3].lower() not in MONTHS:
        return None
    month = MONTHS.index(mon[:3].lower()) + 1
    year = today.year + (1 if (month, day) < (today.month, today.day) else 0)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def dates(text: str, today: date) -> tuple[date | None, date | None]:
    m = re.search(r"\b(\d{1,2})\s*(?:-|–|to|until|till)\s*(\d{1,2})\s+([A-Za-z]{3,})", text)
    if m:
        return _date(int(m.group(1)), m.group(3), today), _date(int(m.group(2)), m.group(3), today)
    found = [_date(int(d), mon, today) for d, mon in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,})", text)]
    found = [d for d in found if d]
    if len(found) >= 2:
        return found[0], found[1]
    if len(found) == 1:
        return found[0], found[0]  # a day trip
    return None, None


def rule_request(text: str, today: date) -> Request:
    t = text.lower()
    r = Request(source="rules")
    r.city = next((c for c in CITIES if c.lower() in t), "")
    r.out, r.back = dates(text, today)
    r.traveller = next((k for k in EMPLOYEES if re.search(rf"\bfor {k}\b", t)), "ananya")
    m = re.search(r"\bfor (?:a |an |the )?((?!" + "|".join(EMPLOYEES) + r")[a-z][a-z \-]{3,40}?)(?:[,.]|$| with| and)", t)
    if m:
        r.purpose = m.group(1).strip()
    r.prefer = "morning" if "morning" in t else "evening" if "evening" in t else ""
    return r


SCHEMA = {"type": "object", "properties": {
    "city": {"type": "string", "enum": [*CITIES, ""]},
    "out_as_written": {"type": "string"}, "back_as_written": {"type": "string"},
    "traveller_first_name": {"type": "string"}, "purpose": {"type": "string"},
    "prefer": {"type": "string", "enum": ["morning", "evening", ""]}},
    "required": ["city", "out_as_written", "back_as_written", "traveller_first_name", "purpose", "prefer"],
    "additionalProperties": False}


def llm_request(llm: LLM, text: str, today: date) -> Request:
    system = ("An employee asks for a business trip from Bengaluru. Extract the destination city (one of: "
              + ", ".join(CITIES) + ", or empty), the outbound and return dates copied exactly as written, the "
              "traveller's first name if they book for someone else (else empty), the purpose in a few words, "
              "and whether they prefer morning or evening flights.")
    raw = llm.complete_json(system, text, SCHEMA)
    low = text.lower()
    r = Request(source="model")
    r.city = raw.get("city") if raw.get("city") in CITIES and raw["city"].lower() in low else ""
    ow, bw = str(raw.get("out_as_written") or ""), str(raw.get("back_as_written") or "")
    r.out = dates(ow, today)[0] if ow and ow.lower() in low else None
    r.back = dates(bw, today)[0] if bw and bw.lower() in low else r.out
    if r.out is None:  # the model's split didn't hold up; read the dates from the message itself
        r.out, r.back = dates(text, today)
    name = str(raw.get("traveller_first_name") or "").lower()
    r.traveller = name if name in EMPLOYEES and name in low else "ananya"
    purpose = str(raw.get("purpose") or "")
    r.purpose = purpose if purpose and all(w in low for w in purpose.lower().split()[:2]) else rule_request(text, today).purpose
    r.prefer = raw.get("prefer") if raw.get("prefer") in ("morning", "evening") else ""
    return r
