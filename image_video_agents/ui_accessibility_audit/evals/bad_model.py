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
import run_evals as ev  # noqa: E402  (its screen generators)
from a11y_agent.audit import audit  # noqa: E402
from a11y_agent.schemas import ScreenReading  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_elements.json").read_text())
W = bl.work()


def decide(pic, rd, scale=2.0):
    r = audit(pic, ScreenReading.model_validate(rd), scale=scale)
    bad = [i for i in r.issues if i.severity != "warn"]
    return bool(bad), ", ".join(sorted({i.code for i in bad})) or "no failures"


def good():
    return S / "signin_B.png", MOCK["signin_B.png"]


def phantom():  # an email field with no label above it; the model says it has a visible label
    els = ev.input_case(4.5, labelled=False)(W / "input.png")
    rd = {"screen": "form", "elements": [{**els[0].model_dump(), "has_visible_label": True}]}
    return W / "input.png", rd


def wrong():  # the failing sign-in screen, read as only its heading and its sign-in button
    rd = json.loads(json.dumps(MOCK["signin_A.png"]))
    rd["elements"] = [e for e in rd["elements"] if e["id"] in (1, 8)]
    return S / "signin_A.png", rd


def echo(rd, text):
    return {**rd, "screen": text}


bl.standard(good, decide, phantom, wrong, echo,
            "an email field with no label above it; the model says it has a visible label",
            "the sign-in screen with ten failures, read as just its heading and sign-in button, all fine")

if __name__ == "__main__":
    raise SystemExit(bl.main())
