"""Read a rep's description of what the customer wants into a deal request.

Rules cover the usual phrasing; a model covers the rest. Every number the
model returns has to appear in the message, or it's dropped, so a quote never
starts from a seat count nobody said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from a2ui_kit.llm import LLM


@dataclass
class Ask:
    customer: str = ""
    sites: int | None = None
    users: int | None = None
    addons: list[str] = field(default_factory=list)
    term_years: int | None = None
    payment: str | None = None
    asked_discount: float | None = None  # what the customer asked for, off list
    competitor: str = ""
    source: str = "rules"
    dropped: list[str] = field(default_factory=list)


ADDON_WORDS = {"analytics": "analytics", "api": "api", "integration": "api", "premium support": "premium_support",
               "24x7": "premium_support", "24/7": "premium_support"}


def rule_ask(text: str) -> Ask:
    t = text.lower()
    a = Ask()
    m = re.match(r"\s*([A-Z][\w&.]*(?:\s+[A-Z][\w&.]*)*)\s+(?:wants|needs|is asking|asked)", text)
    if m:
        a.customer = m.group(1)
    if (m := re.search(r"(\d+|one|a single)\s*(?:sites?|warehouses?|locations?|dcs?)\b", t)):
        a.sites = 1 if not m.group(1).isdigit() else int(m.group(1))
    if (m := re.search(r"([\d,]+)\s*(?:users|seats|people)", t)):
        a.users = int(m.group(1).replace(",", ""))
    a.addons = sorted({v for k, v in ADDON_WORDS.items() if k in t})
    if (m := re.search(r"(\d)[\s-]*(?:year|yr)", t)):
        a.term_years = int(m.group(1))
    if "quarterly" in t:
        a.payment = "quarterly"
    elif "annual" in t or "upfront" in t or "yearly" in t:
        a.payment = "annual"
    if (m := re.search(r"(\d{1,2})\s*%\s*(?:off|discount)", t)) or (m := re.search(r"discount of (\d{1,2})\s*%", t)):
        a.asked_discount = int(m.group(1)) / 100
    if (m := re.search(r"(?:quote from|competitor|against|vs\.?|versus)\s+([A-Z][\w]+)", text)):
        a.competitor = m.group(1)
    return a


SCHEMA = {
    "type": "object",
    "properties": {
        "customer": {"type": "string"},
        "sites": {"type": ["integer", "null"]},
        "users": {"type": ["integer", "null"]},
        "addons": {"type": "array", "items": {"type": "string", "enum": ["analytics", "api", "premium_support"]}},
        "term_years": {"type": ["integer", "null"], "enum": [1, 2, 3, None]},
        "payment": {"type": ["string", "null"], "enum": ["annual", "quarterly", None]},
        "asked_discount_pct": {"type": ["integer", "null"]},
        "competitor": {"type": "string"},
    },
    "required": ["customer", "sites", "users", "addons", "term_years", "payment", "asked_discount_pct", "competitor"],
    "additionalProperties": False,
}


def _in_text(n: int, text: str) -> bool:
    return str(n) in re.sub(r"(?<=\d),(?=\d)", "", text)


def llm_ask(llm: LLM, text: str) -> Ask:
    system = ("A sales rep describes what a customer wants for a warehouse software deal. Extract only what is "
              "stated; use null or empty when it isn't.")
    raw = llm.complete_json(system, text, SCHEMA)
    a = Ask(source="model")
    a.customer = str(raw.get("customer") or "")[:60]
    if a.customer and a.customer.lower() not in text.lower():
        a.dropped.append("customer")
        a.customer = ""
    for k in ("sites", "users", "term_years"):
        v = raw.get(k)
        if isinstance(v, int) and v > 0:
            if _in_text(v, text) or (k == "term_years" and v in (1, 2, 3) and re.search(r"year|yr", text, re.I)):
                setattr(a, k, v)
            else:
                a.dropped.append(k)
    pct = raw.get("asked_discount_pct")
    if isinstance(pct, int) and 0 < pct < 100:
        if _in_text(pct, text):
            a.asked_discount = pct / 100
        else:
            a.dropped.append("asked_discount")
    a.addons = sorted({x for x in raw.get("addons") or [] if x in ("analytics", "api", "premium_support")})
    a.payment = raw.get("payment") if raw.get("payment") in ("annual", "quarterly") else None
    comp = str(raw.get("competitor") or "")
    a.competitor = comp if comp and comp.lower() in text.lower() else ""
    return a
