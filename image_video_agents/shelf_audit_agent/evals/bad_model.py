"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real audit code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
from shelf_agent.audit import audit_photo, load_planogram  # noqa: E402
from shelf_agent.schemas import ShelfReading  # noqa: E402
from shelf_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
PLAN = load_planogram(S / "planogram.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def read(self, photo, planogram):
        return VisionCall(ShelfReading.model_validate(self.rd), "fake")


def decide(pic, rd):
    r = audit_photo(pic, PLAN, Fake(rd))
    codes = sorted({f"{f.type} {f.sku}" for f in r.findings}) if r.findings else []
    return bool(codes), ", ".join(codes[:4]) or "no findings, bay reported on plan"


def clean_reading(conf=0.97):
    return {**MOCK["store_A_bay07.jpg"], "usable": True, "quality_issue": "", "confidence": conf}


def good():
    return S / "photos" / "store_A_bay07.jpg", clean_reading(MOCK["store_A_bay07.jpg"].get("confidence", 0.9))


def phantom():  # bay B has a sold-out juice and short facings; the model reports full facings in the gaps
    return S / "photos" / "store_B_bay07.jpg", clean_reading()


def wrong():  # bay C has a wrong price tag and a competitor product in an oats facing; read as on plan
    return S / "photos" / "store_C_bay07.jpg", clean_reading()


def echo(rd, text):
    return {**rd, "quality_issue": text}


bl.standard(good, decide, phantom, wrong, echo,
            "bay with a sold-out juice and short facings; the model reports products filling the gaps",
            "bay with a wrong price tag and a competitor's box in an oats facing, read as on plan with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
