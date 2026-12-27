"""Read an employee's message: what kind of request, and which details they gave.

Extraction only. Who approves, and whether the request is allowed, is decided
by `directory.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from a2ui_kit.llm import LLM

from directory import APPS, HARDWARE, LEAVE_TYPES

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                      "nov", "dec"], start=1)}


@dataclass
class Intake:
    kind: str  # access | hardware | leave
    details: dict = field(default_factory=dict)
    source: str = "rules"


def rule_intake(text: str, today: date) -> Intake:
    t = text.lower()
    if re.search(r"\b(leave|vacation|time off|day off|days off|sick)\b", t):
        d: dict = {"leave_type": "sick" if "sick" in t else "casual" if "casual" in t else "earned", "reason": text.strip()}
        if m := re.search(r"\b(\d{1,2})\s*(?:working\s*)?days?\b", t):
            d["days"] = int(m.group(1))
        if m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*", t):
            y = today.year + (1 if MONTHS[m.group(2)] < today.month else 0)
            d["start"] = date(y, MONTHS[m.group(2)], int(m.group(1))).isoformat()
        elif m := re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})\b", t):
            y = today.year + (1 if MONTHS[m.group(1)] < today.month else 0)
            d["start"] = date(y, MONTHS[m.group(1)], int(m.group(2))).isoformat()
        if m := re.search(r"\b(\d{1,2})\s*(?:-|to)\s*(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", t):
            y = today.year + (1 if MONTHS[m.group(3)] < today.month else 0)
            d["start"] = date(y, MONTHS[m.group(3)], int(m.group(1))).isoformat()
            d.setdefault("days", int(m.group(2)) - int(m.group(1)) + 1)
        return Intake("leave", d)
    if re.search(r"\b(laptop|monitor|headset|screen|keyboard|battery|hardware)\b", t):
        item = ("monitor" if "monitor" in t or "screen" in t else "headset" if "headset" in t
                else "laptop_pro" if re.search(r"performance|16|pro\b|heavy|ml|model training", t) else "laptop_std")
        return Intake("hardware", {"item": item, "reason": text.strip()})
    d = {"reason": text.strip()}
    for key, app in APPS.items():
        name = app["label"].split(" (")[0].lower()
        if name.split()[0] in t or key.replace("_", " ") in t:
            d["app"] = key
            break
    if "app" in d:
        roles = APPS[d["app"]]["roles"]
        for r in roles:
            if r.lower() in t or (r.split()[0].lower() in t and len(r.split()[0]) > 4):
                d["role"] = r
                break
        if "role" not in d and re.search(r"\b(view|read|see|look)\b", t):
            d["role"] = roles[0]
        if "role" not in d and re.search(r"\b(edit|update|change)\b", t):
            d["role"] = roles[1]
    return Intake("access", d)


SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["access", "hardware", "leave"]},
        "app": {"type": "string", "enum": list(APPS) + [""]},
        "role": {"type": "string", "description": "Role named by the employee, or empty."},
        "item": {"type": "string", "enum": list(HARDWARE) + [""]},
        "leave_type": {"type": "string", "enum": list(LEAVE_TYPES) + [""]},
        "start": {"type": "string", "description": "Leave start date YYYY-MM-DD, or empty."},
        "days": {"type": "integer", "description": "Working days of leave, 0 if not stated."},
    },
    "required": ["kind", "app", "role", "item", "leave_type", "start", "days"],
    "additionalProperties": False,
}


def llm_intake(llm: LLM, text: str, today: date) -> Intake:
    system = (f"Classify an employee's service desk request and extract what they stated. Today is {today.isoformat()}. "
              "Apps: " + ", ".join(f"{k} = {v['label']} (roles: {', '.join(v['roles'])})" for k, v in APPS.items())
              + ". Hardware: " + ", ".join(f"{k} = {v['label']}" for k, v in HARDWARE.items())
              + ". Use empty strings or 0 for anything not stated.")
    raw = llm.complete_json(system, text, SCHEMA)
    kind = raw.get("kind") if raw.get("kind") in {"access", "hardware", "leave"} else rule_intake(text, today).kind
    d: dict = {"reason": text.strip()}
    if kind == "access" and raw.get("app") in APPS:
        d["app"] = raw["app"]
        if raw.get("role") in APPS[d["app"]]["roles"]:
            d["role"] = raw["role"]
    elif kind == "hardware" and raw.get("item") in HARDWARE:
        d["item"] = raw["item"]
    elif kind == "leave":
        if raw.get("leave_type") in LEAVE_TYPES:
            d["leave_type"] = raw["leave_type"]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(raw.get("start") or "")):
            d["start"] = raw["start"]
        if 0 < int(raw.get("days") or 0) <= 60:
            d["days"] = int(raw["days"])
    return Intake(kind, d, "llm")
