"""Read playbook parameters from a clause.

Rules handle this contract's wording. A model can read wording the rules
don't know, but each value it returns must come with an evidence quote, and
the quote must appear word for word in the clause and contain the value. A
value without matching evidence is dropped, and the clause is graded as if it
didn't say.
"""

from __future__ import annotations

import re

from a2ui_kit.llm import LLM
from playbook import WORDS

PARAMS = {
    "fees": ["payment_days"],
    "term": ["renewal_notice_days"],
    "termination": ["convenience_days"],
    "liability": ["cap_months"],
    "indemnity": ["ip_indemnity"],
    "data": ["breach_notice_hours"],
    "confidentiality": ["survival_years"],
    "law": ["governing_law"],
    "assignment": ["vendor_free_assignment"],
    "sla": ["availability_pct", "credits_sole_remedy"],
}


def _n(s: str) -> int | None:
    s = s.lower()
    m = re.search(r"\((\d+)\)", s) or re.search(r"\b(\d+)\b", s)
    if m:
        return int(m.group(1))
    return next((v for k, v in WORDS.items() if re.search(rf"\b{k}\b", s)), None)


def rule_params(clause: str, text: str) -> dict:
    t = text.lower()
    p: dict = {}
    if clause == "fees" and (m := re.search(r"within ([\w\s()-]+?) days", t)):
        p["payment_days"] = _n(m.group(1))
    if clause == "term" and "renews automatically" in t and (m := re.search(r"at least ([\w\s()-]+?) days", t)):
        p["renewal_notice_days"] = _n(m.group(1))
    if clause == "termination" and (m := re.search(r"convenience on ([\w\s()-]+?) days", t)):
        p["convenience_days"] = _n(m.group(1))
    if clause == "liability" and (m := re.search(r"in the ([\w\s()-]+?) months", t)):
        p["cap_months"] = _n(m.group(1))
    if clause == "indemnity":
        p["ip_indemnity"] = "intellectual property" in t and "indemnif" in t
    if clause == "data" and (m := re.search(r"within ([\w\s()-]+?) (days|hours)", t)):
        n = _n(m.group(1))
        p["breach_notice_hours"] = n * 24 if m.group(2) == "days" and n else n
    if clause == "confidentiality" and (m := re.search(r"survive for ([\w\s()-]+?) years", t)):
        p["survival_years"] = _n(m.group(1))
    if clause == "law" and (m := re.search(r"governed by the laws of (?:the )?([\w\s]+?)(?:,|\.| and)", text)):
        p["governing_law"] = m.group(1).strip()
    if clause == "assignment":
        p["vendor_free_assignment"] = bool(re.search(r"vendor may assign.*without .*consent", t))
    if clause == "sla":
        if (m := re.search(r"(\d{2}(?:\.\d+)?)%", t)):
            p["availability_pct"] = float(m.group(1))
        p["credits_sole_remedy"] = "sole remedy" in t or "exclusive remedy" in t
    return p


SCHEMA = {
    "type": "object",
    "properties": {
        "params": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "value": {"type": ["number", "string", "boolean", "null"]},
                           "evidence": {"type": "string", "description": "exact words from the clause"}},
            "required": ["name", "value", "evidence"], "additionalProperties": False}},
    },
    "required": ["params"],
    "additionalProperties": False,
}


def _evidence_ok(value, evidence: str, text: str) -> bool:
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    if not evidence or norm(evidence) not in norm(text):
        return False
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, (int, float)):
        ev = norm(evidence)
        n = value / 24 if "day" in ev and value % 24 == 0 and value >= 24 else value
        nums = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", ev)} | {float(v) for k, v in WORDS.items() if k in ev}
        return float(value) in nums or float(n) in nums
    return norm(str(value)) in norm(evidence)


def llm_params(llm: LLM, clause: str, text: str) -> tuple[dict, list[str]]:
    """Returns (params, names dropped for missing or wrong evidence)."""
    wanted = PARAMS.get(clause, [])
    system = ("Read one contract clause and return the parameters asked for. For each, give the value and an "
              "evidence quote copied word for word from the clause. Use null when the clause doesn't say. "
              "Durations: days as a number of days, breach notice as a number of hours, cap as months of fees, "
              "survival as years. Parameters: " + ", ".join(wanted))
    raw = llm.complete_json(system, text, SCHEMA)
    out, dropped = {}, []
    for item in raw.get("params") or []:
        name = item.get("name")
        if name not in wanted:
            continue
        value = item.get("value")
        if value is None:
            continue
        if _evidence_ok(value, str(item.get("evidence") or ""), text):
            out[name] = value
        else:
            dropped.append(name)
    return out, dropped
