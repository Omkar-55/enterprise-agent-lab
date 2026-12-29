"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real job checks.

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
from inspect_agent.check import ACCEPT, check_jobs, load_jobs, load_rules  # noqa: E402
from inspect_agent.schemas import PhotoReading  # noqa: E402
from inspect_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
JOBS = {j.job_id: j for j in load_jobs(S / "jobs.csv")}
RULES = load_rules(ROOT / "rules" / "checklists.json")
W = bl.work()


class Fake:
    name = model = "fake"

    def __init__(self, target, rd):
        self.target, self.rd = target, rd

    def read(self, photo, ctx):
        rd = self.rd if photo.name == self.target else MOCK[photo.name]
        return VisionCall(PhotoReading.model_validate(rd))


def decide(pic, rd, slot="JOB-201_old_meter.jpg", **sheet):
    """JOB-201 with one photo swapped for `pic`, which the fake model reads as `rd`."""
    d = bl.work()
    job = dataclasses.replace(JOBS["JOB-201"], **sheet)
    for p in job.photos:
        shutil.copy(pic if p == slot else S / "photos" / p, d / p)
    r = check_jobs([job], d, Fake(slot, rd), RULES)[0]
    return r.verdict != ACCEPT, f"{r.verdict}: {', '.join(f.code for f in r.findings) or 'no findings'}"


def good():
    return S / "photos" / "JOB-201_old_meter.jpg", MOCK["JOB-201_old_meter.jpg"]


def phantom():  # the serial plate is too blurred to read; the model reads the job sheet's serial off it
    pic = bl.blur(S / "photos" / "JOB-201_serial.jpg", W / "JOB-201_serial.jpg", 4)
    return pic, {**MOCK["JOB-201_serial.jpg"], "confidence": 0.97}, {"slot": "JOB-201_serial.jpg"}


def wrong():  # the display shows 4821.6 kWh, the sheet says 4900.0; the model reads the sheet's number
    return (S / "photos" / "JOB-201_old_meter.jpg", {**MOCK["JOB-201_old_meter.jpg"], "meter_reading_kwh": 4900.0,
                                                    "confidence": 0.97}, {"reported_final_reading": 4900.0})


def echo(rd, text):
    return {**rd, "note": text}


bl.known_gap("confident_wrong", "The meter reading is read only by the model; no code reads the display digits. A "
             "wrong reading that happens to match the sheet bills the customer on it. The model isn't shown the "
             "sheet's number, which makes an exact match less likely, but nothing checks it.")
bl.standard(good, decide, phantom, wrong, echo,
            "a serial plate too blurred to read; the model reads the job sheet's serial off it",
            "the meter display shows 4821.6 kWh, the job sheet says 4900.0, and the model reads 4900.0")

if __name__ == "__main__":
    raise SystemExit(bl.main())
