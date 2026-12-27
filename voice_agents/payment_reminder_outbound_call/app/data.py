"""Mock lender systems for a fictional credit card issuer ("Kosha Finance").

Accounts, consent records and the do-not-call list would come from the core banking /
collections platform in a real deployment.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from datetime import datetime

# Simulated "now" (IST) so calling-window rules are reproducible. Override with DEMO_NOW.
DEMO_NOW = datetime.fromisoformat(os.getenv("DEMO_NOW", "2026-12-29T11:30:00+05:30"))

LENDER = "Kosha Finance"
AGENT_NAME = "Asha"
CALL_WINDOW = (8, 19)          # local hours [start, end): 8 am to 7 pm in the customer's time zone
MAX_ATTEMPTS_PER_DAY = 3
MAX_PROMISE_DAYS = 7           # promise-to-pay dates further out need a specialist

_ACCOUNTS = {
    "ACC-201": {"name": "Rahul Verma", "birth_year": 1991, "phone": "+91 98860 11223", "tz": "Asia/Kolkata",
                "total_due": 18600, "min_due": 1860, "due_date": "2026-12-24", "consent_autocall": True,
                "opted_out": False, "attempts_today": 0, "payments": []},
    "ACC-202": {"name": "Sneha Iyer", "birth_year": 1988, "phone": "+91 99450 22334", "tz": "Asia/Kolkata",
                "total_due": 42000, "min_due": 4200, "due_date": "2026-12-17", "consent_autocall": True,
                "opted_out": False, "attempts_today": 1,
                "payments": [{"amount": 4200, "date": "2026-12-28", "channel": "UPI", "status": "processing"}]},
    "ACC-203": {"name": "Farhan Ali", "birth_year": 1979, "phone": "+91 90080 33445", "tz": "Asia/Kolkata",
                "total_due": 9100, "min_due": 910, "due_date": "2026-12-20", "consent_autocall": False,
                "opted_out": False, "attempts_today": 0, "payments": []},
    "ACC-204": {"name": "Kavya Nair", "birth_year": 1995, "phone": "+91 97400 44556", "tz": "Asia/Kolkata",
                "total_due": 6400, "min_due": 640, "due_date": "2026-12-22", "consent_autocall": True,
                "opted_out": True, "attempts_today": 0, "payments": []},
    "ACC-205": {"name": "Deepak Rao", "birth_year": 1983, "phone": "+971 50 555 0199", "tz": "Asia/Dubai",
                "total_due": 27500, "min_due": 2750, "due_date": "2026-12-23", "consent_autocall": True,
                "opted_out": False, "attempts_today": 0, "payments": []},
    "ACC-206": {"name": "Ananya Ghosh", "birth_year": 1990, "phone": "+91 98300 55667", "tz": "Asia/Kolkata",
                "total_due": 15200, "min_due": 1520, "due_date": "2026-12-21", "consent_autocall": True,
                "opted_out": False, "attempts_today": 3, "payments": []},
}


@dataclass
class Ledger:
    accounts: dict = field(default_factory=lambda: copy.deepcopy(_ACCOUNTS))
    promises: list = field(default_factory=list)
    links_sent: list = field(default_factory=list)
    disputes: list = field(default_factory=list)
    hardship_cases: list = field(default_factory=list)
    callbacks: list = field(default_factory=list)
    opt_outs: list = field(default_factory=list)

    def next_id(self, prefix: str, seq: list, base: int) -> str:
        return f"{prefix}-{base + len(seq) + 1}"
