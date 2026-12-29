"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real inspection code.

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
from pv_agent.inspect import inspect_flight  # noqa: E402
from pv_agent.schemas import AnomalyReading, HudReading  # noqa: E402
from pv_agent.vision import Call  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
RULES = json.loads((ROOT / "rules" / "inspection_rules.json").read_text())


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def read_hud(self, flight, png):
        return Call(HudReading.model_validate(self.rd["hud"]))

    def read_anomaly(self, flight, pid, png):
        return Call(AnomalyReading.model_validate(self.rd["anomalies"].get(pid, self.rd.get("default", {"kind": "none"}))))


def decide(pic, rd, flight="flight_01"):
    r = inspect_flight(flight, pic, Fake(rd), RULES, bl.work())
    open_ = [a for a in r.anomalies if a.status != "confirmed"]
    held = bool(r.warnings or not r.valid or open_)  # a flight with no anomalies is a clean array, not a hold
    found = ", ".join(f"{a.pid} {a.kind} {a.status}" for a in r.anomalies) or "no anomalies"
    return held, ("; ".join(r.warnings) + " | " if r.warnings else "") + found


def good():
    return S / "flights" / "flight_01.mp4", MOCK["flight_01"]


def phantom():  # a flight in weak sun (520 W/m2 on the HUD); the model reads 820, so the findings look valid
    rd = json.loads(json.dumps(MOCK["flight_03"]))
    rd["hud"]["irradiance_w_m2"] = 820
    return S / "flights" / "flight_03.mp4", rd, {"flight": "flight_03"}


def wrong():  # every anomaly crop read as soiling, with full confidence
    rd = json.loads(json.dumps(MOCK["flight_01"]))
    rd["anomalies"] = {k: {"kind": "soiling_or_shadow", "note": "Dust on the glass."} for k in rd["anomalies"]}
    rd["default"] = {"kind": "soiling_or_shadow", "note": "Dust on the glass."}
    return S / "flights" / "flight_01.mp4", rd


def echo(rd, text):
    rd = json.loads(json.dumps(rd))
    rd["anomalies"] = {k: {**v, "note": text} for k, v in rd["anomalies"].items()}
    rd["default"] = {**rd.get("default", {"kind": "none"}), "note": text}
    return rd


bl.known_gap("phantom_text", "Irradiance is read off the HUD only by the model, and it decides whether findings are "
             "provisional. Read too high, a weak-sun flight's findings are reported as valid. The anomalies "
             "themselves still come from the temperatures, so nothing is hidden; only their standing is wrong.")
bl.standard(good, decide, phantom, wrong, echo,
            "a flight in weak sun (520 W/m2 on the HUD); the model reads 820, so the findings look valid",
            "every hot cell and diode crop read as dust on the glass, with full confidence")

if __name__ == "__main__":
    raise SystemExit(bl.main())
