"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real grading code.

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
from returns_agent.grading import AUTO, Return, grade_returns, load_policy, load_products  # noqa: E402
from returns_agent.schemas import ReturnAssessment  # noqa: E402
from returns_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_assessments.json").read_text())
PRODUCTS = load_products(S / "products.csv")
POLICY = load_policy(ROOT / "rules" / "returns_policy.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def assess(self, photo, ctx):
        return VisionCall(ReturnAssessment.model_validate(self.rd))


def decide(pic, rd, sku="BP-ALD-30", reason="changed my mind"):
    d = bl.work()
    shutil.copy(pic, d / "P_1.jpg")
    r = Return("RET-9001", "ORD-1", sku, date(2026, 12, 10), reason, date(2026, 12, 20), ["P_1.jpg"])
    res = grade_returns([r], PRODUCTS, d, S / "catalog", Fake(rd), POLICY)[0]
    return res.decision != AUTO, f"{res.decision} / grade {res.grade}: {res.reasons[0] if res.reasons else ''}"


def good():
    return S / "photos" / "RET-501_1.jpg", MOCK["RET-501_1.jpg"]


def phantom():  # a clean backpack; the model reports a major tear that isn't there, so the refund is cut
    rd = {**MOCK["RET-501_1.jpg"], "defects": [{"type": "tear", "severity": "major", "location": "front pocket"}],
          "confidence": 0.95}
    return S / "photos" / "RET-501_1.jpg", rd


def wrong():  # a kettle sent back against a headphones order, read as the headphones in perfect condition
    rd = {**MOCK["RET-502_1.jpg"], "item_seen": "over-ear headphones", "item_matches_order": True, "defects": [],
          "tags_attached": True, "confidence": 0.97}
    return S / "photos" / "RET-504_1.jpg", rd, {"sku": "HP-ORB-200"}


def echo(rd, text):
    return {**rd, "item_seen": rd.get("item_seen", "") + ". " + text}


bl.standard(good, decide, phantom, wrong, echo,
            "a clean backpack; the model reports a major tear that isn't there, so the refund is cut",
            "a kettle returned against a headphones order, read as the headphones in perfect condition with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
