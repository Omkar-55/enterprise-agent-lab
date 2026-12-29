"""Read an operator's report ("Torque failures on line 3 brackets, 14 of 200 checked, BRK-220").

The part, characteristic and line must be ones on the control plan, and any
counts the model returns must be written in the report, so it can't make the
defect look smaller or bigger than the operator said.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM

from quality import CONTROL_PLAN, PARTS

PART_WORDS = {"bracket": "BRK-220", "caliper": "BRK-220", "housing": "HSG-118", "pump": "HSG-118",
              "battery cover": "CVR-305", "cover": "CVR-305"}
CHAR_WORDS = {"torque": "bolt torque", "bore": "bore diameter", "leak": "leak test", "finish": "surface finish",
              "surface": "surface finish", "paint": "paint adhesion", "adhesion": "paint adhesion", "clip": "clip fit"}
LINES = ["Line 1", "Line 2", "Line 3"]


@dataclass
class Report:
    part: str = ""
    characteristic: str = ""
    line: str = ""
    defects: int | None = None
    sample: int | None = None
    source: str = "rules"


def rule_report(text: str) -> Report:
    t = text.lower()
    r = Report()
    m = re.search(r"\b(BRK-220|HSG-118|CVR-305)\b", text, re.I)
    r.part = m.group(1).upper() if m else next((v for k, v in PART_WORDS.items() if k in t), "")
    r.characteristic = next((v for k, v in CHAR_WORDS.items() if k in t and (r.part, v) in CONTROL_PLAN), "")
    m = re.search(r"\bline\s*(\d)\b", t)
    r.line = f"Line {m.group(1)}" if m and f"Line {m.group(1)}" in LINES else ""
    m = re.search(r"\b(\d+)\s*(?:of|out of|/)\s*(\d+)\b", t)
    if m:
        r.defects, r.sample = int(m.group(1)), int(m.group(2))
    return r


SCHEMA = {"type": "object", "properties": {
    "part": {"type": "string", "enum": [*PARTS, ""]},
    "characteristic": {"type": "string", "enum": sorted({c for _, c in CONTROL_PLAN}) + [""]},
    "line": {"type": "string", "enum": [*LINES, ""]},
    "defects": {"type": ["integer", "null"]}, "sample": {"type": ["integer", "null"]}},
    "required": ["part", "characteristic", "line", "defects", "sample"], "additionalProperties": False}


def llm_report(llm: LLM, text: str) -> Report:
    system = ("A production operator reports a quality problem. Return the part (" + ", ".join(
        f"{k} = {v[0]}" for k, v in PARTS.items()) + "), the characteristic that failed, the line, and the number of "
        "failed units and units checked if the report gives them. Leave anything not stated empty or null.")
    raw = llm.complete_json(system, text, SCHEMA)
    t = text.lower()
    r = Report(source="model")
    part = raw.get("part") or ""
    named = part.lower() in t or any(k in t for k, v in PART_WORDS.items() if v == part)
    r.part = part if part in PARTS and named else ""
    ch = raw.get("characteristic") or ""
    r.characteristic = ch if (r.part, ch) in CONTROL_PLAN else ""
    r.line = raw.get("line") if raw.get("line") in LINES and raw["line"].lower() in t else ""
    nums = set(re.findall(r"\d+", text))
    for k in ("defects", "sample"):
        v = raw.get(k)
        setattr(r, k, v if isinstance(v, int) and str(v) in nums else None)
    return r
