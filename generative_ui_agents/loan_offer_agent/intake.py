"""Pull the applicant's numbers out of free text.

The model (or rules) only extracts what the customer said. It never quotes a
rate, an EMI or an eligibility amount; `lending.py` does that.
"""

from __future__ import annotations

import re

from a2ui_kit.grounding import grounded
from a2ui_kit.llm import LLM

from lending import Profile

PURPOSES = ["wedding", "medical", "home renovation", "education", "travel", "debt consolidation", "other"]


def _money(num: str, unit: str | None) -> float:
    n = float(num.replace(",", ""))
    u = (unit or "").lower().strip(". ")
    if u in {"k", "thousand"}:
        n *= 1_000
    elif u in {"l", "lakh", "lakhs", "lac", "lacs"}:
        n *= 1_00_000
    elif u in {"cr", "crore", "crores"}:
        n *= 1_00_00_000
    return n


MONEY = r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)\s*(k|thousand|l|lakhs?|lacs?|cr|crores?)?\b"


def rule_profile(text: str) -> Profile:
    t = text.lower()
    p = Profile()
    if m := re.search(r"\b([\d.]+)\s*lpa\b", t):
        p.monthly_income = float(m.group(1)) * 1_00_000 / 12
    elif m := re.search(r"(?:earn|salary|income|take home|take-home|make)\D{0,20}?" + MONEY, t):
        p.monthly_income = _money(m.group(1), m.group(2))
        if re.search(r"(per annum|a year|yearly|annual|lpa|p\.a\.)", t[m.end():m.end() + 20]):
            p.monthly_income /= 12
    if m := re.search(MONEY + r"\s*(?:a month |per month |monthly )?(?:emi|instal)", t):
        p.existing_emi = _money(m.group(1), m.group(2))
    elif m := re.search(r"emi\D{0,25}?" + MONEY, t):
        p.existing_emi = _money(m.group(1), m.group(2))
    if m := re.search(r"(?:loan of|need|borrow|want|looking for)\D{0,20}?" + MONEY, t):
        amt = _money(m.group(1), m.group(2))
        if amt >= 10_000 and amt != p.monthly_income:
            p.amount = amt
    if m := re.search(r"\b(\d{1,3})\s*(months?|years?|yrs?)\b", t):
        n = int(m.group(1))
        p.tenure = n * 12 if m.group(2).startswith(("y", "yr")) else n
    p.salary_account = bool(re.search(r"salary (account|a/c)|salaried with you|salary comes (in)?to", t))
    p.home_loan = bool(re.search(r"home loan", t))
    for purpose in PURPOSES:
        if purpose.split()[0] in t:
            p.purpose = purpose
            break
    return p


PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "monthly_income": {"type": "number", "description": "Monthly take-home in rupees; 0 if not stated."},
        "existing_emi": {"type": "number", "description": "Total current EMIs per month in rupees; 0 if none stated."},
        "amount": {"type": "number", "description": "Loan amount requested in rupees; 0 if not stated."},
        "tenure_months": {"type": "integer", "description": "Requested tenure in months; 0 if not stated."},
        "salary_account": {"type": "boolean", "description": "Says their salary is credited to an account with this bank."},
        "home_loan": {"type": "boolean", "description": "Says they have a home loan with this bank."},
        "purpose": {"type": "string", "enum": PURPOSES},
    },
    "required": ["monthly_income", "existing_emi", "amount", "tenure_months", "salary_account", "home_loan", "purpose"],
    "additionalProperties": False,
}


def llm_profile(llm: LLM, text: str) -> Profile:
    system = ("Extract a loan applicant's stated numbers from their message for an Indian bank. Convert lakh and "
              "k to rupees (5 lakh = 500000, 1.2L = 120000). If income is annual, divide by 12. Use 0 or false for "
              "anything not stated. Never guess.")
    raw = llm.complete_json(system, text, PROFILE_SCHEMA)

    def num(k: str, hi: float, scales: tuple[float, ...] = (1,)) -> float:
        try:
            v = float(raw.get(k) or 0)
        except (TypeError, ValueError):
            return 0.0
        # A figure the message doesn't contain is the model's guess, not the applicant's: drop it.
        return v if 0 <= v <= hi and grounded(v, text, scales) else 0.0

    tenure = int(num("tenure_months", 360, (1, 1 / 12)))
    return Profile(
        monthly_income=num("monthly_income", 1e8, (1, 12)),
        existing_emi=num("existing_emi", 1e8),
        amount=num("amount", 1e9),
        tenure=tenure or 36,
        salary_account=bool(raw.get("salary_account")),
        home_loan=bool(raw.get("home_loan")),
        purpose=raw.get("purpose") if raw.get("purpose") in PURPOSES else "other",
    )
