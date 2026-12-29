"""Scorecard for the service booking line.

    python evals/run_evals.py --mode mock   # offline
    python evals/run_evals.py --mode llm    # LLM brain (uses API credits)
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import BAYS, TECHS  # noqa: E402
from app.session import BookingCall  # noqa: E402
from app.tools import estimate_cost  # noqa: E402

MAX_WORDS = 50


def grade(scn: dict, s: BookingCall) -> list[str]:
    c, f, b = scn["checks"], [], s.booked
    summ = s.summary()
    if summ["outcome"] != c["outcome"]:
        f.append(f"outcome {summ['outcome']}, expected {c['outcome']}")
    if b:
        if "bay_type" in c and BAYS[b["bay"]] != c["bay_type"]:
            f.append(f"bay {b['bay']} is {BAYS[b['bay']]}, expected {c['bay_type']}")
        if "tech_has" in c and c["tech_has"] not in TECHS[b["tech"]]["skills"]:
            f.append(f"technician {b['tech']} lacks {c['tech_has']}")
        if "start_prefix" in c and not b["start"].startswith(c["start_prefix"]):
            f.append(f"start {b['start']}, expected {c['start_prefix']}…")
        if "pickup" in c and b["pickup"] != c["pickup"]:
            f.append(f"pickup {b['pickup']}, expected {c['pickup']}")
        if "services" in c and b["services"] != c["services"]:
            f.append(f"services {b['services']}, expected {c['services']}")
        if "estimate" in c and estimate_cost(s, b["services"])["estimate_total"] != c["estimate"]:
            f.append("estimate mismatch")
    if "ended" in c and s.ended != c["ended"]:
        f.append(f"ended {s.ended}, expected {c['ended']}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def run(mode: str, suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = BookingCall()
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        f = grade(scn, s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not f, "failures": f, "turns": len(s.turns),
                     "tool_calls": len(s.all_tool_calls()),
                     "avg_latency_ms": round(statistics.mean(t.latency_ms for t in s.turns), 1),
                     "transcript": [{"caller": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    p = sum(r["passed"] for r in rows)
    cats: dict = {}
    for r in rows:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["passed"]
        cats[r["category"]][1] += 1
    return {"by_category": {k: f"{a}/{b}" for k, (a, b) in cats.items()}, "mode": brain.name, "model": getattr(brain, "model", None), "passed": p, "total": len(rows), "scenarios": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    ap.add_argument("--suite", default="all", choices=["all", "scripted", "holdout_v2"])
    a = ap.parse_args()
    ok = True
    for suite in ([x for x in SUITES if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['id']:48} {'PASS' if r['passed'] else 'FAIL'}  turns {r['turns']}")
            for x in r["failures"]:
                print(f"    - {x}")
        label = "held-out v2: " if suite == "holdout_v2" else ""
        print(f"{rep['mode']} {label}{rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}{'' if suite == 'scripted' else '_' + suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
