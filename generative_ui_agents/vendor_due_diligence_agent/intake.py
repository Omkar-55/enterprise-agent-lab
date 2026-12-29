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
from a2ui_kit import guard

KINDS = {
    "security": ("SOC 2 or ISO 27001 report", [r"soc ?2", r"iso(?:\s*/\s*iec)?\s*27001"]),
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


# Words that say the document isn't in hand yet: a promise, a plan, a draft, or a "not".
NOT_YET = re.compile(
    r"\b(will|would|shall|going to|expect(?:ed|s|ing)?|promis(?:e|ed|es|ing)|plan(?:s|ned)? to|soon|pending|awaiting|"
    r"await(?:ed|ing)?|in progress|under review|being (?:signed|reviewed|drafted|renewed)|draft(?:ed)?|"
    r"applied for|requested|asked for|chasing|still with|by (?:end of|next|monday|tuesday|wednesday|thursday|friday|\d)|"
    r"next (?:week|month|quarter)|not (?:yet )?(?:received|signed|sent|in|arrived|available)|"
    r"(?:has|have|had|is|are|was|were)n't|(?:has|have|had) not|no (?:soc|iso|dpa|report|certificate)|says it will)\b")


def rule_document(text: str) -> Document:
    t = text.lower()
    for check, (label, pats) in KINDS.items():
        if any(re.search(p, t) for p in pats):
            d = Document(check=check, label=label, detail=text.strip().rstrip("."))
            if NOT_YET.search(t):
                d.problem = (f"That sounds like the {label.lower()} isn't in hand yet. I'll resolve the finding once "
                             "it has actually arrived; tell me then.")
                return d
            if check == "insurance":
                c = _cover(text)
                if c is None:
                    d.problem = "How much is the new cover? Give the amount in crore."
                elif c < REQUIRED_COVER:
                    d.problem = f"₹{c:g} crore is still below the ₹{REQUIRED_COVER} crore standard."
            if check == "security" and re.search(r"type\s*(?:i|1|one)\b", t):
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

# Words that mean the document isn't in hand, or not all of it ("will", "draft", "quote", "expired",
# "except", "not"): ask instead of resolving a finding.
GUARD_KINDS = ("negation", "exception", "condition", "not_done")
EXAMPLE = "Signed DPA received today"


def hold(text: str) -> guard.Hold | None:
    return guard.check(text, GUARD_KINDS)
