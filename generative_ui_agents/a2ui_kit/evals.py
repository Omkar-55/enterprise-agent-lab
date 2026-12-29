"""A tiny harness for the scenario evals in each demo's eval/ folder.

Each case is one JSON line: {"id", "text" (or any input), "expect": {field: value}}.
A predictor returns a dict of fields, plus "review": True when the reader isn't
sure and the case should go to a person instead of being decided.

Three numbers come out:
  right       cases where every expected field matches
  to a person cases the reader flagged for review (right or wrong)
  unreviewed  cases that are wrong and were NOT flagged: the errors that would
              go through without anyone looking. This is the one to drive to zero.

Sets: cases.jsonl is the development set (what the rules are improved against);
test.jsonl is frozen and never used to change the rules.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(cases: list[dict], predict: Callable[[dict], dict]) -> dict:
    fields = sorted({f for c in cases for f in c["expect"]})
    hits = {f: 0 for f in fields}
    counts = {f: 0 for f in fields}
    passed = review = unreviewed = 0
    misses = []
    for c in cases:
        got = predict(c)
        wrong = {f: (got.get(f), v) for f, v in c["expect"].items() if got.get(f) != v}
        flagged = bool(got.get("review"))
        for f in c["expect"]:
            counts[f] += 1
            hits[f] += f not in wrong
        passed += not wrong
        review += flagged
        unreviewed += bool(wrong) and not flagged
        if wrong:
            misses.append((c["id"], wrong, flagged))
    return {"n": len(cases), "passed": passed, "review": review, "unreviewed": unreviewed,
            "field_acc": {f: hits[f] / counts[f] for f in fields if counts[f]}, "misses": misses,
            "fields": sum(hits.values()) / max(1, sum(counts.values()))}


def line(res: dict) -> str:
    n = res["n"]
    return (f"right {res['passed']} of {n} ({res['passed'] / n:.0%}) · to a person {res['review']} · "
            f"wrong and unreviewed {res['unreviewed']} ({res['unreviewed'] / n:.0%})")


def report(name: str, res: dict) -> str:
    out = [f"{name}: {line(res)}"]
    for cid, wrong, flagged in res["misses"]:
        out.append(f"  {'flagged' if flagged else 'UNREVIEWED'} {cid}: "
                   + "; ".join(f"{f} got {g!r}, expected {e!r}" for f, (g, e) in wrong.items()))
    return "\n".join(out)


def main(here: Path, predict_rules: Callable[[dict], dict],
         predict_model: Callable[[Any], Callable[[dict], dict]] | None,
         sets: tuple[str, ...] = ("cases.jsonl", "test.jsonl")) -> None:
    """Command line for one demo's eval.

        python eval_x.py             rules only, no key needed
        python eval_x.py --model     the model reader (with the demo's checks), from .env
        python eval_x.py --compare   rules and model side by side
    """
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="store_true", help="use the model reader from .env")
    ap.add_argument("--compare", action="store_true", help="run rules and model side by side")
    args = ap.parse_args()
    readers = [("rules", predict_rules)]
    if args.model or args.compare:
        if predict_model is None:
            print("This eval has no model path: the logic is code, so rules are the only reader.")
        else:
            from a2ui_kit.llm import get_llm
            llm = get_llm()
            if llm.is_mock:
                raise SystemExit("No model configured. Put OPENROUTER_API_KEY or DEEPSEEK_API_KEY in .env "
                                 "(see .env.example), then run this again.")
            label = f"model ({llm.provider} / {llm.model})"
            readers = ([("rules", predict_rules)] if args.compare else []) + [(label, predict_model(llm))]
    for s in sets:
        cases = load(here / "eval" / s)
        results = [(name, run(cases, p)) for name, p in readers]
        if len(results) == 1:
            print(f"[{results[0][0]}] " + report(s, results[0][1]))
        else:
            print(f"{s} ({len(cases)} cases)")
            for name, res in results:
                print(f"  {name:<40} {line(res)}")
            for name, res in results:
                for cid, wrong, flagged in res["misses"]:
                    print(f"    {name}: {'flagged' if flagged else 'UNREVIEWED'} {cid} "
                          + "; ".join(f"{f} got {g!r}, expected {e!r}" for f, (g, e) in wrong.items()))
