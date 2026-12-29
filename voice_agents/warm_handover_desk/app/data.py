from __future__ import annotations

import copy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DESK = yaml.safe_load((ROOT / "desk.yaml").read_text())
COMPANY = DESK["company"]


def desk_state() -> dict:
    st = copy.deepcopy(DESK)
    st.update(account=None, verified=None, tries=0, issue=None, tried={}, line=None, mood=None, speaker_note=None, on_behalf=None,
              handover=None, outcome=None, callback=None, colleague_qa=[], pending_question=None)
    return st
