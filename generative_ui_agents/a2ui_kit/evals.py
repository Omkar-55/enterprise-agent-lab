"""A tiny harness for the scenario evals in each demo's eval/ folder.

Each case is one JSON line: {"id", "text" (or any input), "expect": {field: value}}.
A case passes when every expected field matches. Development sets are what the
rules were written against; held-out sets were written afterwards and never used
to change the rules, so their number is the honest one.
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
    passed, misses = 0, []
    for c in cases:
        got = predict(c)
        wrong = {f: (got.get(f), v) for f, v in c["expect"].items() if got.get(f) != v}
        for f in c["expect"]:
            counts[f] += 1
            hits[f] += f not in wrong
        passed += not wrong
        if wrong:
            misses.append((c["id"], wrong))
    field_acc = {f: hits[f] / counts[f] for f in fields if counts[f]}
    return {"n": len(cases), "passed": passed, "field_acc": field_acc, "misses": misses,
            "fields": sum(hits.values()) / max(1, sum(counts.values()))}


def report(name: str, res: dict) -> str:
    lines = [f"{name}: {res['passed']} of {res['n']} cases fully correct ({res['passed'] / res['n']:.0%}); "
             f"fields {res['fields']:.0%}"]
    for cid, wrong in res["misses"]:
        lines.append(f"  miss {cid}: " + "; ".join(f"{f} got {g!r}, expected {e!r}" for f, (g, e) in wrong.items()))
    return "\n".join(lines)


def main(here: Path, predict_rules: Callable[[dict], dict], predict_model: Callable[[Any], Callable[[dict], dict]],
         sets: tuple[str, ...] = ("cases.jsonl", "heldout.jsonl")) -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="store_true", help="use the model reader from .env instead of the rules")
    args = ap.parse_args()
    if args.model:
        from a2ui_kit.llm import get_llm
        llm = get_llm()
        predict = predict_model(llm)
        print(f"Reader: model ({llm.provider} / {llm.model}), with the demo's grounding checks")
    else:
        predict = predict_rules
        print("Reader: rules")
    for s in sets:
        print(report(s, run(load(here / "eval" / s), predict)))
