"""Scenario eval for the fraud scorecard: does it recommend what an experienced analyst would?

    python eval_scorecard.py

Each case is a set of facts about an alert and the action an analyst would take.
eval/cases.jsonl holds the five demo alerts; eval/heldout.jsonl was written
afterwards and never used to tune the points or bands. No model is involved:
the scorecard is code, so this measures the rules a risk team would tune.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from a2ui_kit import evals  # noqa: E402
from fraud import Alert, band, recommend, score  # noqa: E402


def predict(c):
    a = Alert(c["id"], "eval", 1000, 5000, "Pune", "card", [], c["flags"])
    s = score(a)[0]
    return {"action": recommend(a), "band": band(s), "score": s}


if __name__ == "__main__":
    for name in ("cases.jsonl", "heldout.jsonl"):
        cases = evals.load(HERE / "eval" / name)
        res = evals.run(cases, predict)
        print(evals.report(name, res))
        for c in cases:
            p = predict(c)
            if p["action"] != c["expect"]["action"]:
                print(f"    {c['id']} {c['name']}: score {p['score']} ({p['band']})")
