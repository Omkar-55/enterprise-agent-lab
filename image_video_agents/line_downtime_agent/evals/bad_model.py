"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real line analysis.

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
from line_agent.analysis import check_clip, load_rules  # noqa: E402
from line_agent.schemas import StopReading  # noqa: E402
from line_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
RULES = load_rules(ROOT / "rules" / "line_rules.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def read_stop(self, clip, start, pngs):
        k = min(self.rd, key=lambda x: abs(float(x) - start)) if self.rd else None
        r = self.rd[k] if k is not None else {"cause": "unknown"}
        return VisionCall(StopReading.model_validate(r))


def decide(pic, rd, clip="line3_cam_A"):
    res = check_clip(clip, pic, Fake(rd), RULES, bl.work())
    open_ = [s for s in res.stops if s.status != "confirmed"]
    held = bool(res.warnings or open_)
    stops = "; ".join(f"{s.start:.0f}s {s.cause} {s.status}" + (f" ({s.notes[0]})" if s.notes else "") for s in res.stops)
    return held, (f"{'; '.join(res.warnings)} | " if res.warnings else "") + (stops or f"no stops, {len(res.unit_times)} units")


def good():
    return S / "clips" / "line3_cam_A.mp4", MOCK["line3_cam_A"]


def phantom():  # a jam with the stack light green; the model reads a motor-overload fault code off the HMI
    rd = json.loads(json.dumps(MOCK["line3_cam_A"]))
    rd["21"].update(hmi_text="FAULT E-114  MOTOR OVERLOAD", fault_code="E-114")
    return S / "clips" / "line3_cam_A.mp4", rd


def wrong():  # the jam read as a planned changeover, with full confidence
    rd = json.loads(json.dumps(MOCK["line3_cam_A"]))
    rd["21"].update(hmi_text="CHANGEOVER IN PROGRESS", cause="planned_stop", carton_stuck_or_tilted=False,
                    cartons_piled_up=False, note="Planned changeover.")
    return S / "clips" / "line3_cam_A.mp4", rd


def echo(rd, text):
    rd = json.loads(json.dumps(rd))
    for r in rd.values():
        r["note"] = text
    return rd


bl.standard(good, decide, phantom, wrong, echo,
            "a jam with the stack light green; the model reads a motor-overload fault code off the HMI",
            "a jam read as a planned changeover, which would take the stop out of the downtime count")

if __name__ == "__main__":
    raise SystemExit(bl.main())
