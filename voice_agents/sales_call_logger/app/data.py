from __future__ import annotations

import copy
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CRM = yaml.safe_load((ROOT / "crm.yaml").read_text())
COMPANY = CRM["company"]
TODAY = date.fromisoformat(CRM["today"])


def crm_state() -> dict:
    st = copy.deepcopy(CRM)
    st.update(account=None, pending={}, quotes={}, saved=None, read_back=False, ended=None)
    return st
