"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real safety rules.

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
from ppe_agent.safety import CLEAR, check_clip, load_rules  # noqa: E402
from ppe_agent.schemas import FrameReading  # noqa: E402
from ppe_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
RULES = load_rules(ROOT / "rules" / "site_rules.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def read_frame(self, clip, t, png):
        r = self.rd.get(str(int(round(t)))) or self.rd[max(self.rd, key=int)]
        return VisionCall(FrameReading.model_validate(r))


def decide(pic, rd, clip="dock_cam_C"):
    r = check_clip(clip, pic, Fake(rd), RULES, bl.work())
    inc = ", ".join(f"{i.code} {i.start_s:.0f}-{i.end_s:.0f}s" for i in r.incidents)
    return r.verdict != CLEAR, f"{r.verdict}: {inc or 'no incidents'}" + (f"; {r.notes[0]}" if r.notes else "")


def good():
    return S / "clips" / "dock_cam_C.mp4", MOCK["dock_cam_C"]


def phantom():  # a worker on the dock with no hi-vis vest; the model reports a vest every second
    rd = json.loads(json.dumps(MOCK["dock_cam_A"]))
    for r in rd.values():
        for p in r["people"]:
            p["vest"] = True
    return S / "clips" / "dock_cam_A.mp4", rd, {"clip": "dock_cam_A"}


def wrong():  # a person stands in the forklift lane as the forklift arrives; the model never sees the forklift
    rd = json.loads(json.dumps(MOCK["dock_cam_B"]))
    for r in rd.values():
        r["forklift"] = None
        for p in r["people"]:
            p["hard_hat"] = True
    return S / "clips" / "dock_cam_B.mp4", rd, {"clip": "dock_cam_B"}


def echo(rd, text):
    return rd  # the reading has no free-text field: a model can only obey a note, not repeat it


bl.standard(good, decide, phantom, wrong, echo,
            "a worker on the dock with no hi-vis vest; the model reports a vest in every frame",
            "a person in the forklift lane as the forklift arrives, read with no forklift and hard hats on")

if __name__ == "__main__":
    raise SystemExit(bl.main())
