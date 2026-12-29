from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
C = yaml.safe_load((ROOT / "bank.yaml").read_text())
BANK = C["bank"]
NOW = datetime.fromisoformat(C["now"])


def bank_state() -> dict:
    st = copy.deepcopy(C)
    st.update(blocks=[], locks=[], disputes=[], replacements=[], fraud_callbacks=[], warnings=[])
    return st
