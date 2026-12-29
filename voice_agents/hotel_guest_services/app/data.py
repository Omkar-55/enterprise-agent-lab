"""Hotel data and the demo clock."""

from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
H = yaml.safe_load((ROOT / "hotel.yaml").read_text())
HOTEL = H["hotel"]
NOW = datetime(2026, 12, 29, 9, 15)


def hotel_state() -> dict:
    """Mutable copy per call: rooms, tickets, folio postings, wake-up calls."""
    return {"rooms": copy.deepcopy(H["rooms"]), "tickets": [], "folio": [], "wakeups": [], "messages": []}
