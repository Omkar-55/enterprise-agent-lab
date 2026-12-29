from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
F = yaml.safe_load((ROOT / "shift.yaml").read_text())
COMPANY = F["company"]
NOW = datetime.fromisoformat(F["now"])


def fill_state() -> dict:
    st = copy.deepcopy(F)
    st.update(calls=[], booked=None, opt_outs=[], callbacks=[])
    return st
