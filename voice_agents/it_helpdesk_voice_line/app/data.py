from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
D = yaml.safe_load((ROOT / "directory.yaml").read_text())
COMPANY = D["company"]
NOW = datetime.fromisoformat(D["now"])


def directory() -> dict:
    d = copy.deepcopy(D)
    d.update(tickets=[], incidents=[], access_requests=[], resets=[], unlocks=[], revoked=[])
    return d
