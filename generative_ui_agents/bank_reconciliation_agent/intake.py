"""Read the controller's corrections while the run is paused.

  "Allow up to ₹50 short as bank charges"         -> tolerance 50
  "ACME PVT LTD is Acme Private Limited"           -> alias
  "Skip the salary lines, payroll is done separately" -> exclude "SALARY"

A model may read other wordings, but the amount must be written in the message,
the vendor must be one in the ledger, and an excluded keyword must appear in
the bank statement, so a correction can't invent a rule out of nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM
from a2ui_kit import guard

from recon import VENDORS

MAX_TOLERANCE = 500  # above this a shortfall isn't a bank charge; the controller has to look


@dataclass
class Correction:
    kind: str = ""  # tolerance | alias | exclude | ""
    amount: int | None = None
    bank_name: str = ""
    vendor: str = ""
    keyword: str = ""
    source: str = "rules"


def rule_correction(text: str, narrations: list[str]) -> Correction:
    t = text.lower()
    if re.search(r"charge|toleran|short|difference", t) and (m := re.search(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*)", t)):
        return Correction(kind="tolerance", amount=int(m.group(1).replace(",", "")))
    m = re.search(r"\b([A-Z][A-Z0-9 &.]{2,40}?)\s+(?:is|=|means|is the same as)\s+(.+?)[.]?$", text.strip())
    if m:
        vendor = next((v for v in VENDORS if v.lower() == m.group(2).strip().lower()), "")
        return Correction(kind="alias", bank_name=m.group(1).strip(), vendor=vendor)
    if re.search(r"skip|exclude|ignore|leave out|separately", t):
        words = {w.upper() for w in re.findall(r"[a-z]{3,}", t)}
        words |= {w[:-1] for w in words if w.endswith("S")}  # "refunds" finds REFUND
        rails = {"NEFT", "RTGS", "IMPS", "UPI", "CHQ", "THE", "AND", "LINES", "LINE"}  # too broad to skip on
        found = next((w for n in narrations for w in re.split(r"[^A-Z0-9]+", n.upper()) if w in words and w not in rails), "")
        if not found and "payroll" in t:
            found = "SALARY" if any("SALARY" in n for n in narrations) else ""
        return Correction(kind="exclude", keyword=found)
    return Correction()


SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string", "enum": ["tolerance", "alias", "exclude", ""]},
    "amount": {"type": ["integer", "null"]}, "bank_name": {"type": "string"},
    "vendor": {"type": "string", "enum": [*VENDORS, ""]}, "keyword": {"type": "string"}},
    "required": ["kind", "amount", "bank_name", "vendor", "keyword"], "additionalProperties": False}


def llm_correction(llm: LLM, text: str, narrations: list[str]) -> Correction:
    system = ("A finance controller corrects a bank reconciliation. Classify the message: tolerance (accept a "
              "shortfall up to an amount as bank charges), alias (a payee name on the statement is one of our "
              "vendors), exclude (skip statement lines containing a keyword), or empty. Vendors: " + ", ".join(VENDORS))
    raw = llm.complete_json(system, text, SCHEMA)
    c = Correction(kind=raw.get("kind") or "", source="model")
    nums = {n.replace(",", "") for n in re.findall(r"\d[\d,]*", text)}
    if c.kind == "tolerance":
        a = raw.get("amount")
        c.amount = a if isinstance(a, int) and str(a) in nums else None
    elif c.kind == "alias":
        b = str(raw.get("bank_name") or "")
        c.bank_name = b if b and b.lower() in text.lower() and any(b in n for n in narrations) else ""
        c.vendor = raw.get("vendor") if raw.get("vendor") in VENDORS else ""
    elif c.kind == "exclude":
        k = str(raw.get("keyword") or "").upper()
        c.keyword = k if k and any(k in n for n in narrations) else ""
    return c

# Words that can flip a rule ("don't skip", "everything except", "but not for", "what if"): ask instead
# of changing how the rest of the statement is matched.
GUARD_KINDS = ("negation", "exception", "condition", "hypothetical")
EXAMPLE = "Allow up to ₹50 short as bank charges"


def hold(text: str) -> guard.Hold | None:
    return guard.check(text, GUARD_KINDS)
