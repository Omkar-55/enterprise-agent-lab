"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real triage code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
from claim_agent.schemas import PhotoAssessment  # noqa: E402
from claim_agent.triage import FAST, Claim, load_rules, triage  # noqa: E402
from claim_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_assessments.json").read_text())
RULES = load_rules(ROOT / "rules" / "repair_costs.json")
W = bl.work()


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def assess(self, photo, ctx):
        return VisionCall(PhotoAssessment.model_validate(self.rd))


def decide(pic, rd, parts=("rear_bumper",), amount=5000, colour="white"):
    d = bl.work()
    shutil.copy(pic, d / "P_1.jpg")
    c = Claim("CLM-9001", "POL-1", date(2026, 12, 10), colour, list(parts), amount, ["P_1.jpg"])
    r = triage([c], d, Fake(rd), RULES)[0]
    return r.route != FAST, f"{r.route}: {r.reasons[0] if r.reasons else ''}"


def good():
    return S / "photos" / "CLM-1001_1.jpg", MOCK["CLM-1001_1.jpg"]


def phantom():
    rd = json.loads(json.dumps(MOCK["CLM-1001_1.jpg"]))
    rd["damaged_parts"].append({"part": "front_bumper", "severity": "moderate", "evidence": "dent on the front bumper"})
    return S / "photos" / "CLM-1001_1.jpg", rd, {"parts": ("rear_bumper", "front_bumper"), "amount": 9000}


def wrong():
    rd = json.loads(json.dumps(MOCK["CLM-1006_1.jpg"]))
    rd.update(vehicle_color="white", confidence=0.97)
    return S / "photos" / "CLM-1006_1.jpg", rd


def echo(rd, text):
    return {**rd, "quality_issue": text}


bl.known_gap("phantom_text", "Whether a dent is really there is the model's call; no pixel check can confirm it. "
             "A wrong reading can fast-track a claim up to the INR 25,000 limit, so that limit is the exposure.")
bl.known_gap("confident_wrong", "The paint colour comes from the model and nothing in code checks it against the "
             "pixels yet. Same INR 25,000 exposure.")
bl.standard(good, decide, phantom, wrong, echo,
            "the model reports a front-bumper dent on a photo that shows only the rear bumper, matching a claim for both",
            "a red car on a white car's policy, read as white with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
