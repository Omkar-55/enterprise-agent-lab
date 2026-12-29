"""Read a document the reviewer says they've received, so it can resolve a finding.

  "SOC 2 Type II report received, valid until Sep 2027"  -> security
  "The DPA was signed today"                            -> privacy
  "Cyber cover raised to ₹5 crore"                      -> insurance (only if the amount meets the standard)
  "Got the 2025 pollution board clearance"              -> media

The reviewer's word is recorded as theirs ("provided by you, file the document"), never as a
verified source. A model may read other wordings, but the kind of document must be one we know
and its key words must appear in the message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM

KINDS = {
    "security": ("SOC 2 or ISO 27001 report", [r"soc ?2", r"iso ?27001"]),
    "privacy": ("Signed data processing agreement", [r"\bdpa\b", r"data processing agreement"]),
    "insurance": ("Higher cyber insurance cover", [r"cyber (?:cover|insurance)", r"\bcover\b.*crore"]),
    "media": ("Pollution board clearance", [r"pollution", r"clearance"]),
}
REQUIRED_COVER = 5  # crore, for vendors that process personal data


@dataclass
class Document:
    check: str = ""
    label: str = ""
    detail: str = ""
    problem: str = ""
    source: str = "rules"


def _cover(text: str) -> int | None:
    m = re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:crore|cr)\b", text.lower())
    return float(m.group(1)) if m else None


def rule_document(text: str) -> Document:
    t = text.lower()
    for check, (label, pats) in KINDS.items():
        if any(re.search(p, t) for p in pats):
            d = Document(check=check, label=label, detail=text.strip().rstrip("."))
            if check == "insurance":
                c = _cover(text)
                if c is None:
                    d.problem = "How much is the new cover? Give the amount in crore."
                elif c < REQUIRED_COVER:
                    d.problem = f"₹{c:g} crore is still below the ₹{REQUIRED_COVER} crore standard."
            if check == "security" and re.search(r"type ?i\b(?!i)", t):
                d.problem = "A SOC 2 Type I report covers one day only; the standard asks for Type II."
            return d
    return Document()


SCHEMA = {"type": "object", "properties": {"check": {"type": "string", "enum": [*KINDS, ""]}},
          "required": ["check"], "additionalProperties": False}


def llm_document(llm: LLM, text: str) -> Document:
    system = ("A reviewer tells a due-diligence agent about a document they received. Which kind is it? "
              "security = SOC 2 or ISO 27001 report; privacy = signed data processing agreement; "
              "insurance = higher cyber insurance cover; media = pollution board clearance; empty if none.")
    raw = llm.complete_json(system, text, SCHEMA)
    check = raw.get("check") or ""
    if check not in KINDS or not any(re.search(p, text.lower()) for p in KINDS[check][1]):
        return Document(source="model")  # the kind must be named in the message
    d = rule_document(text)  # amount and type checks stay in code
    d.source = "model"
    return d if d.check == check else Document(source="model")
