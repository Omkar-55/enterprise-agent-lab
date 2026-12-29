"""Evaluate the router two ways.

1. Intent classification on held-out utterances: accuracy, routed-wrong rate, coverage, a threshold
   sweep and the most common confusions. This is how the confidence threshold was chosen.
2. End-to-end call flows: does each scripted call end in the right place?

    python evals/run_evals.py                      # offline naive Bayes classifier
    python evals/run_evals.py --classifier llm     # LLM classifier (uses API credits)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.classifier import make_classifier  # noqa: E402
from app.router import CallState, Router, load_taxonomy  # noqa: E402


def classification(clf, threshold: float) -> dict:
    rows = list(csv.DictReader((ROOT / "evals" / "test_utterances.csv").open()))
    t0 = time.perf_counter()
    preds = [clf.predict(r["utterance"]) for r in rows]
    ms = (time.perf_counter() - t0) * 1000 / len(rows)
    n = len(rows)
    correct = [p.intent == r["expected"] for p, r in zip(preds, rows)]
    sweep = []
    for th in (0.3, 0.4, 0.5, 0.55, 0.6, 0.7, 0.8):
        conf = [(p, r) for p, r in zip(preds, rows) if p.confidence >= th]
        sweep.append({"threshold": th, "routed_directly": round(len(conf) / n, 2),
                      "routed_wrong": round(sum(p.intent != r["expected"] for p, r in conf) / n, 3)})
    confident = [(p, r) for p, r in zip(preds, rows) if p.confidence >= threshold]
    confusions = Counter((r["expected"], p.intent) for p, r in zip(preds, rows) if p.intent != r["expected"])
    return {
        "n": n, "accuracy": round(sum(correct) / n, 3),
        "routed_directly": round(len(confident) / n, 3),
        "routed_wrong": round(sum(p.intent != r["expected"] for p, r in confident) / n, 3),
        "would_clarify": round(1 - len(confident) / n, 3),
        "ms_per_utterance": round(ms, 2), "threshold_sweep": sweep,
        "confusions": [{"expected": e, "got": g, "count": c} for (e, g), c in confusions.most_common(5)],
        "errors": [{"utterance": r["utterance"], "expected": r["expected"], "got": p.intent, "confidence": p.confidence}
                   for p, r in zip(preds, rows) if p.intent != r["expected"]],
    }


def dialogs(router: Router) -> list[dict]:
    out = []
    for d in yaml.safe_load((ROOT / "evals" / "dialogs.yaml").read_text()):
        s, replies = CallState(), []
        for text in d["turns"]:
            if s.ended:
                break
            replies.append(router.handle(s, text))
        e, fails = d["expect"], []
        if s.outcome != e.get("outcome"):
            fails.append(f"outcome {s.outcome}, expected {e.get('outcome')}")
        if "queue" in e and s.queue != e["queue"]:
            fails.append(f"queue {s.queue}, expected {e['queue']}")
        if "reason_contains" in e and e["reason_contains"].lower() not in (s.route_reason or "").lower():
            fails.append(f"reason '{s.route_reason}' lacks '{e['reason_contains']}'")
        if "reply_contains" in e and not any(e["reply_contains"] in r for r in replies):
            fails.append(f"no reply contained '{e['reply_contains']}'")
        out.append({"id": d["id"], "category": d.get("category", "core"), "passed": not fails, "failures": fails, "turns": len(replies),
                    "outcome": s.outcome, "queue": s.queue, "handoff": s.handoff(),
                    "transcript": [{"caller": t, "bot": r} for t, r in zip(d["turns"], replies)]})
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--classifier", default="naive_bayes", choices=["naive_bayes", "llm", "auto"])
    p.add_argument("--mode", choices=["mock", "llm", "auto"], help="same flag as the other voice demos; mock = naive_bayes")
    a = p.parse_args()
    if a.mode:
        a.classifier = {"mock": "naive_bayes"}.get(a.mode, a.mode)
    tx = load_taxonomy()
    clf = make_classifier(tx, a.classifier)
    cls = classification(clf, tx["confidence_threshold"])
    dl = dialogs(Router(tx, clf))
    print(f"Classifier: {clf.name}  (threshold {tx['confidence_threshold']})")
    print(f"  accuracy {cls['accuracy']:.0%} on {cls['n']} held-out utterances · routed directly {cls['routed_directly']:.0%} · "
          f"routed to the wrong team {cls['routed_wrong']:.1%} · would clarify {cls['would_clarify']:.0%} · {cls['ms_per_utterance']} ms each")
    print("  threshold sweep (direct route rate / wrong-team rate):")
    for row in cls["threshold_sweep"]:
        print(f"    {row['threshold']:<5} {row['routed_directly']:>5.0%}  {row['routed_wrong']:>6.1%}")
    for e in cls["errors"]:
        print(f"  miss: \"{e['utterance']}\" -> {e['got']} ({e['confidence']}), expected {e['expected']}")
    print("\nCall flows:")
    for r in dl:
        print(f"  {r['id']:46} {'PASS' if r['passed'] else 'FAIL'}  {r['outcome']} -> {r['queue']}")
        for f in r["failures"]:
            print(f"      - {f}")
    passed = sum(r["passed"] for r in dl)
    cats: dict = {}
    for r in dl:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["passed"]
        cats[r["category"]][1] += 1
    print(f"\n{passed}/{len(dl)} call flows passed · " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in cats.items()))
    (ROOT / "evals" / f"results_{clf.name}.json").write_text(json.dumps({"classification": cls, "dialogs": dl}, indent=2))
    sys.exit(0 if passed == len(dl) else 1)


if __name__ == "__main__":
    main()
