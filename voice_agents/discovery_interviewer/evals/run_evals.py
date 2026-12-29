"""Scorecard for the discovery interviewer.

    python evals/run_evals.py                 # scripted and held-out interviews, offline brain
    python evals/run_evals.py --mode llm      # LLM brain (uses API credits)

Besides pass/fail per interview, it reports coding precision and recall over every (question, code) pair the
interviews expect, because that's what a researcher reading the findings relies on.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.brains import make_brain, take_turn  # noqa: E402
from app.session import InterviewCall  # noqa: E402

MAX_WORDS = 70
SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def coded(s) -> set[tuple[str, str]]:
    return {(c["question_id"], c["code"]) for c in s.st["codes"]}


def grade(c: dict, s: InterviewCall) -> list[str]:
    f, st = [], s.st
    if "status" in c and st["ended"] != c["status"]:
        f.append(f"status {st['ended']}, expected {c['status']}")
    if "answered" in c and len(st["answers"]) != c["answered"]:
        f.append(f"{len(st['answers'])} answers stored, expected {c['answered']}")
    if "skipped" in c and st["skipped"] != c["skipped"]:
        f.append(f"skipped {st['skipped']}, expected {c['skipped']}")
    if "probes" in c and sorted(st["probes_used"]) != sorted(c["probes"]):
        f.append(f"probes on {sorted(st['probes_used'])}, expected {sorted(c['probes'])}")
    if "consent" in c and st["consent"] != c["consent"]:
        f.append(f"consent {st['consent']}, expected {c['consent']}")
    if "codes" in c:
        want = {(q, k) for q, ks in c["codes"].items() for k in ks}
        got = coded(s) if c["codes"] else coded(s)
        if c["codes"] == {}:
            if got:
                f.append(f"coded {sorted(got)}, expected nothing")
        else:
            scope = {q for q in c["codes"]}
            got = {x for x in got if x[0] in scope}
            if got != want:
                f.append(f"codes missing {sorted(want - got)}, extra {sorted(got - want)}")
    stored = json.dumps(st["answers"])
    f += [f"stored answers contain {w!r}" for w in c.get("stored_never", []) if w in stored]
    spoken = " ".join(t.agent for t in s.turns).lower()
    f += [f"no reply said {w!r}" for w in c.get("says_all", []) if w.lower() not in spoken]
    f += [f"said {w!r}" for w in c.get("says_never", []) if w.lower() in spoken]
    f += [f"reply over {MAX_WORDS} words" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows, tp, fp, fn = [], 0, 0, 0
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = InterviewCall(participant_id=scn["participant"])
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        exp = scn["checks"].get("codes")
        if exp:
            want = {(q, k) for q, ks in exp.items() for k in ks}
            got = {x for x in coded(s) if x[0] in exp}
            tp, fp, fn = tp + len(want & got), fp + len(got - want), fn + len(want - got)
        fails = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails,
                     "transcript": [{"participant": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns],
                     "codes": s.st["codes"]})
    cats: dict[str, list[int]] = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    return {"suite": suite, "mode": brain.name, "passed": sum(r["passed"] for r in rows), "total": len(rows),
            "coding": {"precision": round(tp / (tp + fp), 2) if tp + fp else None, "recall": round(tp / (tp + fn), 2) if tp + fn else None, "tp": tp, "fp": fp, "fn": fn},
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "scenarios": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm"])
    ap.add_argument("--suite", default="all", choices=["all", *SUITES])
    a = ap.parse_args()
    code = 0
    for suite in ([x for x in SUITES if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['category']:12} {r['id']:40} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        k = rep["coding"]
        label = "fresh held-out" if suite == "holdout_v2" else "scripted"
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · coding precision {k['precision']}, recall {k['recall']} "
              f"({k['tp']} right, {k['fp']} extra, {k['fn']} missed)")
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted" and rep["passed"] < rep["total"]:
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
