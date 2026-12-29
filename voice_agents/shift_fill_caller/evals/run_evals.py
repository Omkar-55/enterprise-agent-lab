"""Scorecard for the shift fill caller.

    python evals/run_evals.py                 # scripted and held-out campaigns, offline brain
    python evals/run_evals.py --mode llm      # LLM brain (uses API credits)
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

from app.brains import dial, make_brain, take_turn  # noqa: E402
from app.session import FillCampaign  # noqa: E402

MAX_WORDS = 50
SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml"}


def grade(c: dict, s: FillCampaign, first_skipped: dict) -> list[str]:
    f, st = [], s.st
    called = [x["name"].split()[0] for x in st["calls"]]
    if "called" in c and called != c["called"]:
        f.append(f"called {called}, expected {c['called']}")
    if "booked" in c:
        got = st["booked"]["name"].split()[0] if st["booked"] else None
        if got != c["booked"]:
            f.append(f"booked {got}, expected {c['booked']}")
    outs = [x["outcome"] for x in st["calls"]]
    if "outcomes" in c and outs != c["outcomes"]:
        f.append(f"outcomes {outs}, expected {c['outcomes']}")
    if "opt_outs" in c:
        got = [st["staff"][x]["name"].split()[0] for x in st["opt_outs"]]
        if got != c["opt_outs"]:
            f.append(f"opt-outs {got}, expected {c['opt_outs']}")
    for name, why in c.get("skipped", {}).items():
        if why.lower() not in first_skipped.get(name, "").lower():
            f.append(f"{name} skipped for {first_skipped.get(name)!r}, expected {why!r}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "says_any" in c and not any(w.lower() in spoken for w in c["says_any"]):
        f.append(f"no reply said any of {c['says_any']}")
    f += [f"no reply said {w!r}" for w in c.get("says_all", []) if w.lower() not in spoken]
    f += [f"said {w!r}" for w in c.get("says_never", []) if w.lower() in spoken]
    f += [f"reply over {MAX_WORDS} words: {t.agent[:60]!r}" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = FillCampaign()
        first_skipped = None
        for lines in scn["calls"]:
            d = dial(s)
            if first_skipped is None:
                first_skipped = next((tc.result.get("skipped", {}) for tc in d.tool_calls if tc.name == "next_candidate"), {})
            for text in lines:
                if not s.current:
                    break
                take_turn(brain, s, text)
        if scn.get("final_dial"):
            dial(s)
        fails = grade(scn["checks"], s, first_skipped or {})
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails,
                     "transcript": [{"staff": t.staff, "said": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    cats: dict[str, list[int]] = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    return {"suite": suite, "mode": brain.name, "model": getattr(brain, "model", None), "passed": sum(r["passed"] for r in rows), "total": len(rows),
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
        label = {"holdout_v2": "fresh held-out", "holdout_v3": "fresh held-out v3"}.get(suite, "scripted")
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted" and rep["passed"] < rep["total"]:
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
