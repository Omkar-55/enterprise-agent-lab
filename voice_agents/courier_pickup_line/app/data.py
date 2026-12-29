from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
C = yaml.safe_load((ROOT / "courier.yaml").read_text())
COMPANY = C["company"]
NOW = datetime.fromisoformat(C["now"])


def courier_state() -> dict:
    st = copy.deepcopy(C)
    st.update(bookings=[], cancellations=[], reschedules=[], issues=[], freight_callbacks=[])
    return st
