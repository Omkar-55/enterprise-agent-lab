from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
P = yaml.safe_load((ROOT / "policies.yaml").read_text())
INSURER = P["insurer"]
NOW = datetime.fromisoformat(P["now"])


def books() -> dict:
    b = copy.deepcopy(P)
    b.update(claims=[], tows=[], callbacks=[], safety=[])
    return b
