"""Requisitions, candidates and the demo clock."""

from __future__ import annotations

import copy
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((ROOT / "roles.yaml").read_text())
COMPANY = CONFIG["company"]
ROLES = CONFIG["roles"]
PASS_SCORE = CONFIG["pass_score"]
TODAY = date(2026, 12, 29)
NOW = datetime(2026, 12, 29, 11, 0)

_CANDIDATES = {
    "C-301": {"name": "Rahul Kumar", "first": "Rahul", "role": "delivery_associate", "applied": "2026-12-27"},
    "C-302": {"name": "Anitha Reddy", "first": "Anitha", "role": "delivery_associate", "applied": "2026-12-28"},
    "C-303": {"name": "Sameer Khan", "first": "Sameer", "role": "warehouse_picker", "applied": "2026-12-26"},
    "C-304": {"name": "Joseph D'Souza", "first": "Joseph", "role": "delivery_associate", "applied": "2026-12-28"},
}


def candidates() -> dict:
    return copy.deepcopy(_CANDIDATES)


def slots() -> list[dict]:
    return copy.deepcopy(CONFIG["recruiter_slots"])
