from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
C = yaml.safe_load((ROOT / "clinic.yaml").read_text())
CLINIC = C["clinic"]
NOW = datetime.fromisoformat(C["now"])


def clinic_state() -> dict:
    st = copy.deepcopy(C)
    st.update(bookings=[], cancellations=[], emergencies=[], registrations=[], messages=[])
    return st
