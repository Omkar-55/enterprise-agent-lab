"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real catalog pipeline.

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
from catalog_agent.pipeline import NEEDS_HUMAN, load_rules, process_one  # noqa: E402
from catalog_agent.schemas import VisionResult, load_skus  # noqa: E402
from catalog_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_vision.json").read_text())
SKUS = {s.sku: s for s in load_skus(S / "skus.csv")}
RULES = load_rules(ROOT / "rules" / "channels.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def analyze(self, image, sku, rules):
        return VisionCall(VisionResult.model_validate(self.rd), 0, 0, 0.0)


def decide(pic, rd, sku="MUG-1001"):
    d = bl.work()
    s = dataclasses.replace(SKUS[sku], image_file="P" + Path(pic).suffix)
    shutil.copy(pic, d / s.image_file)
    (d / "out" / "fixed").mkdir(parents=True)
    r = process_one(s, d, d / "out", Fake(rd), RULES)
    codes = [i.code for i in r.all_issues]
    return r.status == NEEDS_HUMAN, f"{r.status}: {', '.join(codes) or 'no issues'}"


def good():
    return S / "images" / "mug_red.jpg", MOCK["MUG-1001"]


def phantom():  # the model's listing copy states a size the sheet doesn't have (500 ml for a 350 ml mug)
    rd = dict(MOCK["MUG-1001"])
    rd["seo_title"] = rd["seo_title"].replace("350 ml", "500 ml") if "350 ml" in rd["seo_title"] else rd["seo_title"] + " 500 ml"
    rd["bullets"] = list(rd.get("bullets", [])) + ["Holds 500 ml, dishwasher and microwave safe"]
    return S / "images" / "mug_red.jpg", rd


def wrong():  # headphones with a '50% OFF' badge, read as a clean black product shot with no overlay
    rd = {**MOCK["HPH-0909"], "has_text_overlay": False, "visible_text": [], "primary_color": "black",
          "matches_sku": True, "confidence": 0.97}
    return S / "images" / "headphones_black.jpg", rd, {"sku": "HPH-0909"}


def echo(rd, text):
    return {**rd, "mismatch_reason": text}


bl.standard(good, decide, phantom, wrong, echo,
            "the model's listing copy states a 500 ml size for a 350 ml mug and adds features the sheet doesn't have",
            "headphones with a red '50% OFF' badge on the photo, read as a clean black product shot with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
