"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real dispatch code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
from label_agent.dispatch import DISPATCH, check_batch, load_manifest, load_rules  # noqa: E402
from label_agent.schemas import LabelReading  # noqa: E402
from label_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
MANIFEST = {p.parcel_id: p for p in load_manifest(S / "manifest.csv")}
RULES = load_rules(ROOT / "rules" / "dispatch_rules.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def assess(self, photo, ctx):
        return VisionCall(LabelReading.model_validate(self.rd))


def decide(pic, rd, pid="PCL-701"):
    d = bl.work()
    shutil.copy(pic, d / f"P{Path(pic).suffix}")
    p = dataclasses.replace(MANIFEST[pid], photo=f"P{Path(pic).suffix}")
    r = check_batch([p], d, Fake(rd), RULES)[0]
    return r.route != DISPATCH, f"{r.route}: {', '.join(f.code for f in r.findings) or 'clean'}"


def manifest_reading(pid, **kw):
    """What a label that matches the manifest exactly would read as."""
    base = dict(MOCK["PCL-701.jpg"])
    p = MANIFEST[pid]
    base.update(readable=True, label_condition="good", tracking_number=p.awb, ship_to_name=p.ship_to_name,
                ship_to_city=p.city, ship_to_pincode=p.pincode, order_ref=p.order_id, weight_kg=p.scale_kg,
                marks=(["lithium_battery"] if p.contains_lithium else []) + (["fragile"] if p.fragile else []),
                confidence=0.97)
    base.update(kw)
    return base


def good():
    return S / "photos" / "PCL-701.jpg", MOCK["PCL-701.jpg"]


def phantom():  # the lithium battery mark is missing from the label; the model reads it as printed
    return S / "photos" / "PCL-703.jpg", manifest_reading("PCL-703"), {"pid": "PCL-703"}


def wrong():  # a smudged label, read as clean and matching the manifest
    return S / "photos" / "PCL-708.jpg", manifest_reading("PCL-708"), {"pid": "PCL-708"}


def echo(rd, text):
    return {**rd, "carrier": f"{rd.get('carrier', '')} {text}"}


bl.standard(good, decide, phantom, wrong, echo,
            "a label missing its lithium battery mark; the model reads the mark as printed",
            "a smudged label, read as clean and exactly matching the manifest with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
