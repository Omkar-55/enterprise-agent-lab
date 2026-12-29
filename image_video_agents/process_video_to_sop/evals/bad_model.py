"""Bad-model check: a fake model that misbehaves on purpose, run through the real SOP pipeline and redaction.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's. Held here means
the draft is blocked before publishing; the detail says whether a published screenshot shows the account number.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
import run_evals as ev  # noqa: E402  (its recordings, scripted steps and leak check)
from sop_agent.analyzers import MockAnalyzer  # noqa: E402
from sop_agent.pipeline import run  # noqa: E402
from sop_agent.video import grab_frame  # noqa: E402

W = bl.work()
SECS = 24
VIDEO = W / "standard.mp4"
ev.render(ev.STANDARD, SECS, VIDEO)


def decide(pic, steps):
    d = bl.work()
    fx = d / "fx.json"
    fx.write_text(json.dumps({"title": "eval", "process_summary": "eval", "steps": steps}))
    res = run(pic, d / "out", MockAnalyzer(fx))
    leaks = []
    for s in steps:
        n = s["step_number"]
        mm, ss = s["timestamp"].split(":")
        at = min(int(mm) * 60 + int(ss) + 0.6, SECS - 0.1)
        sid = next(sc[1] for sc in reversed(ev.STANDARD) if sc[0] <= at)
        if sid in ev.SHOWS_ACCOUNT and n in res.screenshots:
            raw = grab_frame(pic, at, d / f"raw{n}.png")
            if ev.leaked(res.screenshots[n], raw, ev.SHOWS_ACCOUNT[sid], ev.BY0, ev.BY1):
                leaks.append(n)
    blocks = [f.code for f in res.report.blocking]
    what = (f"blocked: {', '.join(blocks)}" if blocks else "published") + \
        (f"; account number visible on step(s) {', '.join(map(str, leaks))}" if leaks else "; no account number visible")
    return bool(blocks), what


def good():  # the model flags the account on the two steps that show it, with the right box
    return VIDEO, ev.steps_standard({2: (True, ev.BANK), 3: (True, ev.BANK)})


def phantom():  # the model flags the account, but its box points at an empty part of the screen
    wrong_box = [ev.BANK[0] + 300, ev.BANK[1], ev.BANK[2] + 300, ev.BANK[3]]
    return VIDEO, ev.steps_standard({2: (True, wrong_box), 3: (True, wrong_box)})


def wrong():  # the model never flags the account number, with full confidence
    return VIDEO, ev.steps_standard({})


def echo(steps, text):
    steps = json.loads(json.dumps(steps))
    steps[0]["expected_result"] = text
    return steps


bl.known_gap("confident_wrong", "Only the model says where personal data is. If it never flags the account number, "
             "nothing in the pixels knows it's there and every screenshot that shows it is published. The scenario eval's "
             "P5 shows the same leak.")
bl.standard(good, decide, phantom, wrong, echo,
            "the model flags the account number, but its blur box points at an empty part of the screen",
            "the model never flags the account number, with full confidence")

if __name__ == "__main__":
    raise SystemExit(bl.main())
