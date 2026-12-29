"""Turn a customer's free-text story into an intake plan.

Two interchangeable planners produce the same `Plan`:
  * `rule_plan`  - deterministic keyword/regex extraction (mock mode, tests)
  * `llm_plan`   - an LLM with a strict JSON schema, constrained to the field library

Whatever the LLM returns is filtered against the library and normalised, so a
hallucinated key or a badly formatted date never reaches the form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from a2ui_kit.grounding import grounded
from a2ui_kit.llm import LLM

from fields import BY_TYPE, CLAIM_TYPES, COMMON, all_keys, field_catalog_text


@dataclass
class Plan:
    claim_type: str
    answers: dict[str, str] = field(default_factory=dict)
    summary: str = ""
    source: str = "rules"


TYPE_KEYWORDS = {
    "motor": r"\b(car|bike|scooter|vehicle|rear[- ]?ended|collision|crash|bumper|windshield|two[- ]wheeler|accident)\b",
    "health": r"\b(hospital|admitted|surgery|icu|diagnos\w*|treatment|dengue|fracture|discharged)\b",
    "home": r"\b(fire|burglar\w*|theft|stolen from (my|our) (home|house|flat)|flood\w*|water leak|seepage|short circuit)\b",
    "travel": r"\b(flight|baggage|luggage|airline|trip|airport|visa|abroad)\b",
}

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def classify(text: str) -> str:
    t = text.lower()
    scores = {k: len(re.findall(p, t)) for k, p in TYPE_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "motor"


def parse_date(text: str, today: date) -> str | None:
    t = text.lower()
    if re.search(r"\b(today|this morning|this evening|tonight)\b", t):
        return today.isoformat()
    if re.search(r"\b(yesterday|last night)\b", t):
        return (today - timedelta(days=1)).isoformat()
    m = re.search(r"\b(\d{1,2})\s+days?\s+ago\b", t)
    if m:
        return (today - timedelta(days=int(m.group(1)))).isoformat()
    m = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", t)
    if m:
        return m.group(0)
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t)
    if m:
        d = date(today.year, MONTHS[m.group(2)], int(m.group(1)))
        if d > today:
            d = d.replace(year=today.year - 1)
        return d.isoformat()
    return None


def parse_amount(text: str) -> str | None:
    m = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(k|lakh|lakhs|l)?\b", text, re.I) or \
        re.search(r"\b([\d,]+(?:\.\d+)?)\s*(k|lakh|lakhs)\b", text, re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    n *= 1000 if unit == "k" else 100000 if unit.startswith("l") else 1
    return str(int(n))


def rule_plan(text: str, today: date | None = None) -> Plan:
    today = today or date.today()
    t = text.lower()
    claim_type = classify(text)
    a: dict[str, str] = {"description": text.strip()}

    if d := parse_date(text, today):
        a["incident_date"] = d
    if m := re.search(r"\b([A-Z]{2,4}-?\d{3,6}-?\d{0,6})\b", text):
        if not re.fullmatch(r"[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}", m.group(1)):
            a["policy_number"] = m.group(1)
    if m := re.search(r"\b([A-Z]{2})\s?(\d{1,2})\s?([A-Z]{0,3})\s?(\d{4})\b", text):
        a["vehicle_registration"] = "".join(m.groups())
    if m := re.search(r"\b([6-9]\d{9})\b", text):
        a["contact_phone"] = m.group(1)
    if m := re.search(r"\b(?:at|near|in|on)\s+((?:[A-Z][\w'.-]*\s?){1,4}(?:junction|road|signal|layout|nagar|circle|flyover|mall|airport)?)", text):
        loc = m.group(1).strip()
        if loc.lower() not in {"the", "my", "our"} and not re.match(r"\d", loc):
            a["incident_location"] = loc
    if amt := parse_amount(text):
        a["estimated_cost"] = amt

    if claim_type == "motor":
        if re.search(r"\b(no one|nobody|no injur\w*|not hurt|unhurt|everyone is fine)\b", t):
            a["injuries"] = "no"
        elif re.search(r"\b(injur\w*|hurt|bleeding|fracture|ambulance)\b", t):
            a["injuries"] = "yes"
        if re.search(r"\b(another|other) (car|vehicle|driver|bike)|rear[- ]?ended|hit (me|my|us)|third party\b", t):
            a["third_party_involved"] = "yes"
        elif re.search(r"\b(pothole|skidded|hit a (wall|tree|divider|pole))\b", t):
            a["third_party_involved"] = "no"
        if re.search(r"\b(can'?t|cannot|not) (be )?driv\w*|towed\b", t):
            a["vehicle_drivable"] = "no"
        elif re.search(r"\b(drove (it )?home|still drivable|can drive)\b", t):
            a["vehicle_drivable"] = "yes"
    elif claim_type == "home":
        for peril, pat in {"fire": r"fire|short circuit", "theft": r"theft|burglar|stolen",
                           "water": r"flood|leak|seepage|water"}.items():
            if re.search(pat, t):
                a["peril"] = peril
                break
    elif claim_type == "health":
        if m := re.search(r"\b(?:at|in|to)\s+([A-Z][\w]*(?:\s[A-Z][\w]*)*\s(?:Hospital|Clinic|Medical Centre|Hospitals))", text):
            a["hospital_name"] = m.group(1)
            a.pop("incident_location", None)
        if m := re.search(r"\bwith ([a-z][a-z -]{2,40}?)(?:[.,]|$| and )", t):
            a["diagnosis"] = m.group(1).strip()
        if "cashless" in t:
            a["claim_mode"] = "cashless"
        elif "reimburse" in t:
            a["claim_mode"] = "reimbursement"
        if "admission_date" not in a and "incident_date" in a and re.search(r"admitted", t):
            a["admission_date"] = a["incident_date"]
    elif claim_type == "travel":
        for issue, pat in {"baggage": r"baggage|luggage|bag", "delay": r"delay|cancel", "medical": r"hospital|doctor|medical"}.items():
            if re.search(pat, t):
                a["issue_type"] = issue
                break

    understood = [k for k in a if k != "description"]
    summary = (f"This looks like a **{CLAIM_TYPES[claim_type].split(' (')[0].lower()} claim**. "
               f"I picked up {len(understood)} detail{'s' if len(understood) != 1 else ''} from your message.")
    return Plan(claim_type=claim_type, answers=a, summary=summary, source="rules")


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "claim_type": {"type": "string", "enum": list(CLAIM_TYPES)},
        "extracted": {
            "type": "array",
            "description": "Only facts the customer actually stated. Never guess.",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "enum": all_keys()},
                    "value": {"type": "string"},
                },
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string", "description": "One or two friendly sentences, second person."},
    },
    "required": ["claim_type", "extracted", "summary"],
    "additionalProperties": False,
}


def llm_plan(llm: LLM, text: str, today: date | None = None) -> Plan:
    today = today or date.today()
    system = (
        "You are the intake step of an insurance claims assistant in India. Classify the claim and extract only "
        "facts the customer stated, using the field keys below. Dates as YYYY-MM-DD (today is "
        f"{today.isoformat()}). Amounts as plain rupee integers. Choice fields use the listed option values. "
        "Vehicle registration without spaces. Do not invent policy numbers, names or amounts.\n\n"
        + field_catalog_text()
    )
    raw = llm.complete_json(system, text, PLAN_SCHEMA)
    claim_type = raw.get("claim_type") if raw.get("claim_type") in CLAIM_TYPES else classify(text)
    allowed = {f.key: f for f in COMMON + BY_TYPE[claim_type]}
    answers: dict[str, str] = {"description": text.strip()}
    for item in raw.get("extracted", []):
        key, value = item.get("key"), str(item.get("value", "")).strip()
        f = allowed.get(key)
        if not f or not value or len(value) > 200:
            continue
        if f.kind == "text" and not _in_message(value, text):
            continue  # free text the customer didn't write (a reference, a name) is the model's invention
        if f.kind == "choice" and value not in {v for v, _ in f.options}:
            continue
        if f.kind == "date" and not _valid_past_date(value, today):
            continue
        if f.kind == "number":
            value = re.sub(r"[^\d.]", "", value)
            if not value or not grounded(float(value), text):
                continue  # a figure the customer didn't give is the model's guess
        answers[key] = value
    return Plan(claim_type=claim_type, answers=answers, summary=_safe_summary(str(raw.get("summary", "")), text), source="llm")


def _in_message(value: str, text: str) -> bool:
    """Every 3+ digit run of the value is in the message, and most of its words are."""
    t = re.sub(r"\s+", "", text.lower())
    if any(d not in re.sub(r"\D", "", text) for d in re.findall(r"\d{3,}", value)):
        return False
    words = re.findall(r"[a-z]{3,}", value.lower())
    return not words or sum(w in t for w in words) >= max(1, len(words) // 2 + len(words) % 2)


DECIDES = re.compile(r"\b(approv\w*|accept\w*|settl\w*|paid|pay(ing)? you|covered|guarantee\w*|reject\w*|declin\w*)\b", re.I)


def _safe_summary(summary: str, text: str) -> str:
    """The model's sentence to the customer, unless it states a figure they didn't give or decides the claim:
    intake only gathers facts, and a person decides. Then a plain sentence takes its place."""
    summary = summary.strip()[:400]
    figures = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", summary)]
    if not summary or DECIDES.search(summary) or any(not grounded(f, text) for f in figures if f >= 10):
        return "Here's what I understood from your message."
    return summary


def _valid_past_date(value: str, today: date) -> bool:
    try:
        return date.fromisoformat(value) <= today
    except ValueError:
        return False
