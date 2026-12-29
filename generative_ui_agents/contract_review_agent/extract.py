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


NUMW = r"([\w\s()-]+?)"
TRIGGERS = {  # words that show the clause talks about the term, so a value we can't read means "ask a lawyer"
    "fees": r"pay|invoice|due", "term": r"renew", "termination": r"convenience", "liability": r"liab",
    "data": r"breach|notif", "confidentiality": r"surviv|remain|continue|years", "law": r"\blaws?\b",
    "sla": r"%|availab|uptime", "indemnity": r"indemnif", "assignment": r"assign",
}


def rule_params(clause: str, text: str) -> dict:
    """Values the rules can read, plus "_review" with the reason when the clause should go to a lawyer.

    A clause that clearly talks about the term but whose value the rules can't read is never graded as if
    it said nothing: it goes to a person.
    """
    t = text.lower()
    p: dict = {}

    def first(*patterns):
        for pat in patterns:
            if m := re.search(pat, t):
                return m
        return None

    if clause == "fees" and (m := first(rf"within {NUMW} days", rf"\bnet {NUMW}(?: days|\b)", rf"due {NUMW} days after",
                                        rf"payable {NUMW} days")):
        p["payment_days"] = _n(m.group(1))
    if clause == "term" and re.search(r"renews? automatically|automatically renews?", t) and \
            (m := first(rf"at least {NUMW} days", rf"with {NUMW} days'? notice", rf"giving {NUMW} days")):
        p["renewal_notice_days"] = _n(m.group(1))
    if clause == "termination" and (m := re.search(rf"convenience\b[^.]*?{NUMW} days", t)):
        p["convenience_days"] = _n(m.group(1))
    if clause == "liability" and (m := first(rf"(?:in|during|over) the {NUMW} months")):
        p["cap_months"] = _n(m.group(1))
    if clause == "indemnity":
        p["ip_indemnity"] = "indemnif" in t and bool(re.search(r"intellectual property|patent|copyright|trade ?mark", t))
    if clause == "data" and (m := re.search(rf"within {NUMW} (days|hours)", t)):
        n = _n(m.group(1))
        p["breach_notice_hours"] = n * 24 if m.group(2) == "days" and n else n
    if clause == "confidentiality" and (m := re.search(rf"(?:survive|remain in effect|continue) for {NUMW} years", t)):
        p["survival_years"] = _n(m.group(1))
    if clause == "law":
        name = r"((?:the )?[A-Z][\w]*(?:\s+(?:of|and)\s+[A-Z][\w]*|\s+[A-Z][\w]*)*)"
        if m := (re.search(r"governed by the laws of " + name, text, re.I) or re.search(r"[Tt]he laws of " + name + r" govern", text)):
            p["governing_law"] = re.sub(r"^the ", "", m.group(1).strip())
    if clause == "assignment":
        p["vendor_free_assignment"] = bool(re.search(r"vendor may assign.*without .*consent", t))
    if clause == "sla":
        if (m := re.search(r"(\d{2}(?:\.\d+)?)%", t)):
            p["availability_pct"] = float(m.group(1))
        p["credits_sole_remedy"] = bool(re.search(r"(sole|exclusive) remedy", t))

    missing = [k for k in PARAMS[clause] if p.get(k) is None]
    if missing and re.search(TRIGGERS[clause], t) and clause != "term":
        p["_review"] = f"couldn't read {', '.join(missing).replace('_', ' ')}"
    if clause == "term" and "renew" in t and "renewal_notice_days" not in p and \
            re.search(r"automatic|unless|notice", t):
        p["_review"] = "it talks about renewal but the notice period couldn't be read"
    if clause == "indemnity" and not p["ip_indemnity"] and re.search(r"infring|proprietary", t):
        p["_review"] = "mentions infringement without the words the rules know"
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
