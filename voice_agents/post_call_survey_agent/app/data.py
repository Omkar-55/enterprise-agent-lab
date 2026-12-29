"""Fictional appliance repair company, the customers it surveys after a visit, and survey rules."""

from __future__ import annotations

import copy
from datetime import datetime
from zoneinfo import ZoneInfo

COMPANY = "Fixwell Appliance Care"
IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 29, 11, 30, tzinfo=IST)   # the demo's clock

SURVEY_HOURS = (9, 20)        # local time the dialer may ring
COOLDOWN_DAYS = 30            # don't survey the same customer twice in a month
MAX_ATTEMPTS = 2              # one retry when they ask us to call back later

TEAMS = {
    "safety": {"label": "safety desk", "sla_hours": 1},
    "billing": {"label": "billing team", "sla_hours": 24},
    "field_ops": {"label": "field service supervisor", "sla_hours": 24},
    "parts": {"label": "parts desk", "sla_hours": 48},
    "customer_care": {"label": "customer care team", "sla_hours": 48},
}
TEAM_ORDER = ["safety", "billing", "field_ops", "parts", "customer_care"]   # who owns a mixed complaint

_CONTACTS = {
    "J-5101": dict(name="Meera Iyer", first="Meera", appliance="washing machine", tech="Ravi", visit="2026-12-28",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed=None, attempts=0, open_complaint=False),
    "J-5102": dict(name="Suresh Gowda", first="Suresh", appliance="refrigerator", tech="Imran", visit="2026-12-27",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed="2026-10-02", attempts=0, open_complaint=False),
    "J-5103": dict(name="Kavya Rao", first="Kavya", appliance="air conditioner", tech="Ravi", visit="2026-12-28",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed=None, attempts=1, open_complaint=False),
    "J-5104": dict(name="Farhan Ali", first="Farhan", appliance="microwave", tech="Deepa", visit="2026-12-28",
                   job_status="closed", tz="Asia/Kolkata", opted_out=True, last_surveyed=None, attempts=0, open_complaint=False),
    "J-5105": dict(name="Lakshmi Nair", first="Lakshmi", appliance="dishwasher", tech="Imran", visit="2026-12-26",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed="2026-12-10", attempts=0, open_complaint=False),
    "J-5106": dict(name="Vikram Shetty", first="Vikram", appliance="refrigerator", tech="Deepa", visit="2026-12-27",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed=None, attempts=0, open_complaint=True),
    "J-5107": dict(name="Arjun Mehta", first="Arjun", appliance="water purifier", tech="Deepa", visit="2026-12-28",
                   job_status="closed", tz="Asia/Kolkata", opted_out=False, last_surveyed=None, attempts=0, open_complaint=False),
    "J-5108": dict(name="Pooja Das", first="Pooja", appliance="chimney", tech="Ravi", visit="2026-12-29",
                   job_status="awaiting_parts", tz="Asia/Kolkata", opted_out=False, last_surveyed=None, attempts=0, open_complaint=False),
}


def contacts() -> dict:
    """A fresh copy per call so tests and evals can't leak state into each other."""
    return copy.deepcopy(_CONTACTS)
