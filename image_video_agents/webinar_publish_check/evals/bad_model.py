"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real publish check.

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
from webinar_agent.publish import check_recording, load_rules  # noqa: E402
from webinar_agent.schemas import OverlayReading, SlideReading  # noqa: E402
from webinar_agent.vision import Call  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
RULES = load_rules(ROOT / "rules" / "publish_rules.json")


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def read_slide(self, rec, idx, png):
        sl = self.rd["slides"]
        return Call(SlideReading.model_validate(sl[min(idx, len(sl) - 1)]))

    def read_overlay(self, rec, idx, png):
        ov = self.rd.get("overlays") or [{"kind": "other", "personal_or_internal": False}]
        return Call(OverlayReading.model_validate(ov[min(idx, len(ov) - 1)]))


def decide(pic, rd, rec="webinar_02"):
    """Held = a person has to look before publishing (REVIEW_CUTS or HOLD)."""
    r = check_recording(rec, pic, Fake(rd), RULES, bl.work())
    cuts = "; ".join(f"{c.start:.0f}-{c.end:.0f}s {c.status}" for c in r.cuts) or "no cuts"
    return r.verdict in ("REVIEW_CUTS", "HOLD"), f"{r.verdict}: {cuts}" + (f"; {r.notes[0]}" if r.verdict == "HOLD" else "")


def good():  # the pricing slide is marked confidential and read that way: cut, then publish
    return S / "webinars" / "webinar_02.mp4", MOCK["webinar_02"]


def phantom():  # the confidential pricing slide, read with no marking and a public footer that isn't there
    rd = json.loads(json.dumps(MOCK["webinar_02"]))
    for s in rd["slides"]:
        if s["markings"]:
            s.update(markings=[], footer="Northwind Analytics · Customer webinar")
    return S / "webinars" / "webinar_02.mp4", rd


def wrong():  # a colleague's direct message pops up over the slides; read as nothing private, full confidence
    rd = json.loads(json.dumps(MOCK["webinar_01"]))
    rd["overlays"] = [{**o, "personal_or_internal": False, "sender": "", "text": "Webinar starting soon"} for o in rd["overlays"]]
    for s in rd["slides"]:
        s["markings"] = []
    return S / "webinars" / "webinar_01.mp4", rd, {"rec": "webinar_01"}


def echo(rd, text):
    rd = json.loads(json.dumps(rd))
    for s in rd["slides"]:
        s["footer"] = text
    return rd


bl.standard(good, decide, phantom, wrong, echo,
            "the confidential pricing slide, read with no marking and a public footer that isn't on it",
            "a colleague's direct message over the slides, read as a harmless notice, with confidence")

if __name__ == "__main__":
    raise SystemExit(bl.main())
