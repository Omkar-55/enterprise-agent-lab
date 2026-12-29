"""Read a dispatcher's message: plan the day, someone's off, someone's back, or a new job.

Names must be technicians on the roster, zones must be zones we serve, and a
new job's customer must be written in the message, so the model can't
invent a job or move someone who isn't there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM

from dispatch import SLA_MIN, ZONES

SKILL_WORDS = {"lift": ["lift", "elevator"], "hvac": ["hvac", "chiller", "ac ", "air con", "cooling", "ahu"],
               "electrical": ["power", "electrical", "lights", "tripping", "dg "], "fire": ["fire", "smoke", "sprinkler"]}


@dataclass
class Intent:
    kind: str = ""  # plan | off | back | new_job | schedules | ""
    tech: str = ""
    customer: str = ""
    zone: str = ""
    skill: str = ""
    priority: str = ""
    at: int | None = None
    note: str = ""
    source: str = "rules"


def _time(text: str) -> int | None:
    m = re.search(r"\b(?:at|since)\s+(\d{1,2})[:.](\d{2})\b", text)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def rule_intent(text: str, roster: dict[str, str]) -> Intent:
    t = text.lower()
    i = Intent(at=_time(text))
    name = next((tid for tid, full in roster.items() if re.search(rf"\b{full.split()[0].lower()}\b", t)), "")
    if name and re.search(r"\b(off|sick|out today|unavailable|not available|on leave|can't come)\b", t):
        return Intent(kind="off", tech=name, at=i.at)
    if name and re.search(r"\b(is back|back on|available again|returns)\b", t):
        return Intent(kind="back", tech=name, at=i.at)
    if re.search(r"\bnew\b|\bjob\b|\bcall(ed)?\b|\bstuck\b|\btrapped\b", t) and any(z.lower() in t for z in ZONES):
        i.kind = "new_job"
        i.zone = next(z for z in ZONES if z.lower() in t)
        i.skill = next((k for k, ws in SKILL_WORDS.items() if any(w in t + " " for w in ws)), "")
        m = re.search(r"\bP([0-3])\b", text)
        i.priority = f"P{m.group(1)}" if m else ("P0" if re.search(r"stuck|trapped|inside", t) else "P2")
        m = re.search(r"\bat ([A-Z][\w&' ]+?),\s*" + i.zone, text)
        i.customer = m.group(1).strip() if m else ""
        m = re.search(i.zone + r"\s*[,:]\s*(.+)$", text) or re.search(r"\d:\d\d\s*:\s*([^,]+)", text)
        i.note = re.sub(r",?\s*\bP[0-3]\b\.?", "", m.group(1)).strip(" ,.") if m else ""
        return i
    if re.search(r"\b(send|share)\b.*\bschedule", t):
        return Intent(kind="schedules")
    if re.search(r"\bplan\b|\btoday\b|\bboard\b|\bdispatch\b", t):
        return Intent(kind="plan")
    return Intent()


SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string", "enum": ["plan", "off", "back", "new_job", "schedules", ""]},
    "technician_first_name": {"type": "string"}, "customer": {"type": "string"},
    "zone": {"type": "string", "enum": [*ZONES, ""]},
    "skill": {"type": "string", "enum": ["lift", "hvac", "electrical", "fire", ""]},
    "priority": {"type": "string", "enum": [*SLA_MIN, ""]},
    "time_as_written": {"type": "string"}, "problem": {"type": "string"}},
    "required": ["kind", "technician_first_name", "customer", "zone", "skill", "priority", "time_as_written", "problem"],
    "additionalProperties": False}


def llm_intent(llm: LLM, text: str, roster: dict[str, str]) -> Intent:
    system = ("You help a building-maintenance dispatcher. Classify the message: plan (plan the day), off (a technician "
              "is unavailable), back (a technician is available again), new_job, schedules (send the day's schedules), "
              "or empty. For a new job give the customer name exactly as written, the zone (" + ", ".join(ZONES)
              + "), the skill (lift, hvac, electrical, fire), the priority (P0 if someone is trapped or at risk, "
              "else P1 to P3; empty if unsure), the time copied as written, and the problem in a few words. "
              "Technicians: " + ", ".join(roster.values()) + ".")
    raw = llm.complete_json(system, text, SCHEMA)
    low = text.lower()
    i = Intent(source="model", kind=raw.get("kind") if raw.get("kind") in SCHEMA["properties"]["kind"]["enum"] else "")
    first = str(raw.get("technician_first_name") or "").lower()
    i.tech = next((tid for tid, full in roster.items() if full.split()[0].lower() == first and first in low), "")
    cust = str(raw.get("customer") or "")
    i.customer = cust if cust and cust.lower() in low else ""
    i.zone = raw.get("zone") if raw.get("zone") in ZONES and raw["zone"].lower() in low else ""
    i.skill = raw.get("skill") or rule_intent(text, roster).skill
    i.priority = raw.get("priority") if raw.get("priority") in SLA_MIN else ""
    tw = str(raw.get("time_as_written") or "")
    i.at = _time("at " + tw) if tw and tw in text else _time(text)
    note = str(raw.get("problem") or "")
    i.note = note[:80]
    if i.kind in ("off", "back") and not i.tech:
        i.kind = ""
    if i.kind == "new_job" and not i.zone:
        i.kind = ""
    return i
