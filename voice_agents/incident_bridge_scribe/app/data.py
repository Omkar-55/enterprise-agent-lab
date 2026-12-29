from __future__ import annotations

import copy
import re
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
B = yaml.safe_load((ROOT / "incident.yaml").read_text())
COMPANY = B["company"]
NOW = datetime.fromisoformat(B["now"])
PEOPLE = {name: p for name, p in B["participants"].items()}
FIRST = {name.split()[0].lower(): name for name in PEOPLE}
IC = next(n for n, p in PEOPLE.items() if p["role"] == "incident commander")
COMMS = next(n for n, p in PEOPLE.items() if p["team"] == "comms")
INTERNAL = [re.compile(p, re.I) for p in B["internal_patterns"]]


def bridge_state() -> dict:
    st = copy.deepcopy(B)
    st.update(actions=[], proposals=[], decisions=[], timeline=[], drafts=[], severity_changes=[])
    return st


def person(name: str | None) -> str | None:
    """'ravi', 'Ravi Menon', 'Ravi (payments)' -> 'Ravi Menon'; unknown -> None."""
    if not name:
        return None
    n = name.strip().lower()
    for full in PEOPLE:
        if n == full.lower() or n.split()[0] == full.split()[0].lower():
            return full
    return None
