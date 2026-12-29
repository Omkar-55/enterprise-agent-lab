from __future__ import annotations

import copy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
G = yaml.safe_load((ROOT / "guide.yaml").read_text())
COMPANY = G["company"]


def study_state() -> dict:
    st = copy.deepcopy(G)
    st.update(answers={}, codes=[], probes_used={}, skipped=[], consent=None, ended=None)
    return st
