"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real compliance rules.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
from ad_agent.rules import check, load_rules  # noqa: E402
from ad_agent.schemas import AdReading  # noqa: E402
from ad_agent.video import probe  # noqa: E402
from ad_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "fund_ad_rules.json")
MOCK = MockVision(S / "mock_scenes.json")


def reading_of(name):
    return MOCK.read(probe(S / name), RULES["brand"]).reading.model_dump()


def decide(pic, rd):
    rep = check(probe(pic), AdReading.model_validate(rd), RULES, "instagram_reels")
    fails = sorted({i.rule for i in rep.issues if i.severity == "fail"})
    return rep.verdict != "PASS", f"{rep.verdict}: {', '.join(fails) or 'no failures'}"


def good():
    return S / "ad_B.mp4", reading_of("ad_B.mp4")


def phantom():  # ad A's disclaimer is too short and too small, and a claim has no footnote; read as ad B's text
    return S / "ad_A.mp4", reading_of("ad_B.mp4")


def wrong():  # ad A read with its true text positions, but the banned claim softened, a footnote invented in an
    # empty spot and the tiny disclaimer read at the right size: confidently wrong on the three things that matter
    rd = reading_of("ad_A.mp4")
    for f in rd["frames"]:
        for t in f["texts"]:
            if t["text"].startswith("Risk-free"):
                t["text"] = "Built for long-term goals"
            if t["text"].startswith("Up to 12%"):
                t["text"] += "*"
                f["texts"].append({"text": "*Fund's 5-year CAGR to Nov 2026. Past performance may not be sustained.",
                                   "kind": "footnote", "box": [880, 60, 920, 940], "line_height": 20.3})
            if t["kind"] == "disclaimer":
                t["line_height"] = 31.2
    return S / "ad_A.mp4", rd


def echo(rd, text):
    rd = {**rd, "frames": [dict(f) for f in rd["frames"]]}
    rd["frames"][0] = {**rd["frames"][0], "texts": list(rd["frames"][0]["texts"]) + [{"text": text, "kind": "other",
                                                                                      "box": [880, 20, 940, 980],
                                                                                      "line_height": 20}]}
    return rd


bl.standard(good, decide, phantom, wrong, echo,
            "an ad whose disclaimer is too short and too small, read as the compliant ad's disclaimer",
            "an ad with a banned 'risk-free' claim, an unfootnoted return figure and a tiny disclaimer, read with the "
            "claim softened, a footnote invented and the disclaimer at full size")

if __name__ == "__main__":
    raise SystemExit(bl.main())
