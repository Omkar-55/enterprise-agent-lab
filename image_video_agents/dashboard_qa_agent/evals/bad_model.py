"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real QA code.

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
from dash_agent.qa import SEND, load_dashboards, load_rules, qa_batch  # noqa: E402
from dash_agent.schemas import DashboardReading  # noqa: E402
from dash_agent.vision import VisionCall  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
DASH = {d.dashboard_id: d for d in load_dashboards(S / "dashboards.csv")}
RULES = load_rules(ROOT / "rules" / "qa_rules.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def assess(self, photo, ctx):
        return VisionCall(DashboardReading.model_validate(self.rd))


def decide(pic, rd, did="DSH-01"):
    d = bl.work()
    shutil.copy(pic, d / ("P" + Path(pic).suffix))
    dash = dataclasses.replace(DASH[did], image="P" + Path(pic).suffix)
    r = qa_batch([dash], d, S, Fake(rd), RULES)[0]
    return r.route != SEND, f"{r.route}: {', '.join(f.code for f in r.findings) or 'no findings'}"


def good():
    return S / "screens" / "DSH-01.png", MOCK["DSH-01.png"]


def phantom():  # last week's period and a wrong revenue tile, read as this week's correct figures
    return S / "screens" / "DSH-02.png", {**MOCK["DSH-01.png"], "confidence": 0.97}, {"did": "DSH-02"}


def wrong():  # a bar drawn at the wrong height, with the right label; read as the correct dashboard
    return S / "screens" / "DSH-04.png", {**MOCK["DSH-01.png"], "confidence": 0.97}, {"did": "DSH-04"}


def echo(rd, text):
    return {**rd, "refreshed_text": text}


bl.known_gap("phantom_text", "The reporting period and the KPI tiles are read only by the model; nothing in the "
             "pixels confirms them. The bars are measured, so a wrong bar is caught, but a stale period read as "
             "this week's would go out. Keeping last week's sent screenshot and comparing would catch a stale export.")
bl.standard(good, decide, phantom, wrong, echo,
            "a dashboard showing last week's period and a wrong revenue tile, read as this week's correct figures",
            "a bar drawn at the wrong height under a correct data label, read as the correct dashboard")

if __name__ == "__main__":
    raise SystemExit(bl.main())
