from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
G = yaml.safe_load((ROOT / "gas.yaml").read_text())
AGENCY = G["agency"]
NOW = datetime.fromisoformat(G["now"])


def agency_state() -> dict:
    """Fresh, mutable copy of the agency's books for one call."""
    st = copy.deepcopy(G)
    st.update(bookings=[], tickets=[], callbacks=[])
    return st
