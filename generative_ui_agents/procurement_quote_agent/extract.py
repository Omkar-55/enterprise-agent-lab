"""Read a vendor quote into a Quote.

Two readers: regular expressions (mock mode and fallback) and a model with a
JSON schema. Whatever the model returns goes through a grounding check: a
number it reports has to appear in the quote's own text, or the field is
dropped and shown as "quote doesn't say". A procurement decision can't rest on
a number nobody wrote.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from a2ui_kit.llm import LLM
from procurement import Quote

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _date(text: str) -> date | None:
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})", text)
    if not m or m.group(2).lower()[:3] not in MONTHS:
        return None
    return date(int(m.group(3)), MONTHS.index(m.group(2).lower()[:3]) + 1, int(m.group(1)))


NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
CUR = r"(?:rs\.?|inr|usd|₹|\$)"
AMOUNT = CUR + r"\s*([\d,]+(?:\.\d+)?)\s*(lakh|lac|k)?\b"


def _amount(num: str, unit: str | None) -> float:
    v = _num(num)
    return v * 1e5 if unit in ("lakh", "lac") else v * 1e3 if unit == "k" else v


def rule_extract(vendor: str, text: str, today: date) -> Quote:
    t = text.lower()
    q = Quote(vendor=vendor, source="rules")
    if "usd" in t or "$" in t:
        q.currency = "USD"
    m = re.search(r"(?:grand total|total(?: for \d+ units?)?|for all \d+ units)[^0-9₹$]{0,25}?" + AMOUNT, t) or \
        re.search(AMOUNT + r"[^.]{0,12}(?:for all|for the) \d+ units", t)
    if m:
        q.total_price = _amount(m.group(1), m.group(2))
    if q.total_price is None:
        m = (re.search(AMOUNT + r"\s*(?:per unit|/unit|each|per laptop|\+|plus|excl|incl|\(incl)", t)
             or re.search(r"(?:unit price|unit cost|price per \w+)[^0-9₹$]{0,6}" + AMOUNT, t)
             or re.search(r"unit price[^0-9]{0,15}([\d,]+)()", t))
        if m:
            q.unit_price = _amount(m.group(1), m.group(2) or None)
    if re.search(r"incl(?:usive|\.|uding)?\s*(?:of\s*)?(?:all\s*)?(?:gst|tax)", t):
        q.gst_included = True
    elif re.search(r"(excl(?:uding|\.)?|\+|plus)\s*(?:\d+%\s*)?(?:gst|tax)|gst extra|taxes extra", t):
        q.gst_included = False
    m = re.search(r"(\d+)\s*gb(?: ram)?", t)
    if m:
        q.ram_gb = int(m.group(1))
    w = r"(\d+|one|two|three|four|five)"
    m = (re.search(r"warranty\s*[:\-–]?\s*" + w + r"\s*(?:yr|year|y\b)", t)
         or re.search(w + r"[\s-]*(?:yrs?|years?|y)\b[\s-]*(?:\w+\s){0,2}warranty", t))
    if m:
        g = m.group(1)
        q.warranty_years = int(g) if g.isdigit() else NUM_WORDS[g]
    m = re.search(r"(?:deliver\w*|lead time|ships)[^0-9.]{0,14}(\d+)\s*(working days|days|weeks?)", t)
    if m:
        n = int(m.group(1))
        q.delivery_days = n * 7 if m.group(2).startswith("week") else n
    m = re.search(r"(\d+)%\s*advance|advance\s*(\d+)%", t)
    q.advance_pct = int(m.group(1) or m.group(2)) if m else 0
    m = (re.search(r"\bnet\s*(\d+)", t) or re.search(r"payment\s*(\d+)\s*days", t)
         or re.search(r"(\d+)\s*days\s*(?:credit|payment terms)", t))
    q.credit_days = int(m.group(1)) if m and q.advance_pct < 100 else 0
    if "balance on delivery" in t or "against delivery" in t:
        q.credit_days = 0
    q.valid_until = _date(text)
    return q


SCHEMA = {
    "type": "object",
    "properties": {
        "unit_price": {"type": ["number", "null"]},
        "total_price": {"type": ["number", "null"]},
        "currency": {"type": "string", "enum": ["INR", "USD"]},
        "gst_included": {"type": ["boolean", "null"]},
        "ram_gb": {"type": ["integer", "null"]},
        "warranty_years": {"type": ["integer", "null"]},
        "delivery_days": {"type": ["integer", "null"]},
        "advance_pct": {"type": ["integer", "null"]},
        "credit_days": {"type": ["integer", "null"]},
        "valid_until": {"type": ["string", "null"], "description": "YYYY-MM-DD, only if a date is written"},
    },
    "required": ["unit_price", "total_price", "currency", "gst_included", "ram_gb", "warranty_years",
                 "delivery_days", "advance_pct", "credit_days", "valid_until"],
    "additionalProperties": False,
}

NUMERIC = ["unit_price", "total_price", "ram_gb", "warranty_years", "delivery_days", "advance_pct", "credit_days"]


def _grounded(value: float, text: str) -> bool:
    digits = {re.sub(r"[,\s]", "", m) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    target = f"{value:.2f}".rstrip("0").rstrip(".")
    return target in {d.rstrip("0").rstrip(".") if "." in d else d for d in digits}


def ground(q: Quote, text: str) -> Quote:
    """Drop every model number or date that the quote text doesn't contain."""
    for f in NUMERIC:
        v = getattr(q, f)
        if v not in (None, 0) and not _grounded(v, text):
            setattr(q, f, None)
            q.dropped.append(f)
    if q.valid_until and not (str(q.valid_until.year) in text and str(q.valid_until.day) in text):
        q.valid_until = None
        q.dropped.append("valid_until")
    t = text.lower()
    if q.gst_included is not None and not re.search(r"gst|tax", t):
        q.gst_included = None
        q.dropped.append("gst_included")
    if q.currency == "USD" and not ("usd" in t or "$" in t):
        q.currency = "INR"
        q.dropped.append("currency")
    return q


def llm_extract(llm: LLM, vendor: str, text: str, today: date) -> Quote:
    system = ("Extract the commercial terms from one vendor quote for laptops. Report only what the text states; "
              "use null when it doesn't say. Prices are numbers without commas. advance_pct is the percent paid "
              "before delivery; credit_days is days after invoice for the rest. Today is " + today.isoformat() + ".")
    raw = llm.complete_json(system, text, SCHEMA)
    vu = None
    if isinstance(raw.get("valid_until"), str):
        try:
            vu = datetime.strptime(raw["valid_until"], "%Y-%m-%d").date()
        except ValueError:
            vu = None

    def as_num(k, cast=float):
        try:
            return cast(raw[k]) if raw.get(k) is not None else None
        except (TypeError, ValueError):
            return None

    q = Quote(vendor=vendor, unit_price=as_num("unit_price"), total_price=as_num("total_price"),
              currency=raw.get("currency") if raw.get("currency") in ("INR", "USD") else "INR",
              gst_included=raw.get("gst_included") if isinstance(raw.get("gst_included"), bool) else None,
              ram_gb=as_num("ram_gb", int), warranty_years=as_num("warranty_years", int),
              delivery_days=as_num("delivery_days", int), advance_pct=as_num("advance_pct", int) or 0,
              credit_days=as_num("credit_days", int) or 0, valid_until=vu, source="model")
    return ground(q, text)
