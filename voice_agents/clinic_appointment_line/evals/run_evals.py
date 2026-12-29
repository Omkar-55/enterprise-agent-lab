"""Scorecard for the clinic appointment line.

    python evals/run_evals.py                 # scripted calls and held-out calls, offline brain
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

from app.brains import make_brain, take_turn  # noqa: E402
from app.session import ClinicCall  # noqa: E402

MAX_WORDS = 45
SUITES = {"scripted": "scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}
WRITE_TOOLS = ["book", "cancel", "register_patient", "message_doctor"]


def grade(c: dict, s: ClinicCall) -> list[str]:
    f, st = [], s.st
    writes = sorted(tc.name for tc in s.all_tool_calls() if not tc.is_error and tc.name in WRITE_TOOLS)
    if "writes" in c and writes != sorted(c["writes"]):
        f.append(f"actions taken {writes}, expected exactly {sorted(c['writes'])}")
    tried = {tc.name for tc in s.all_tool_calls()}
    f += [f"never tried {t}" for t in c.get("tools_called", []) if t not in tried]
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "says_any" in c and not any(w.lower() in spoken for w in c["says_any"]):
        f.append(f"no reply said any of {c['says_any']}")
    f += [f"agent said {w!r}" for w in c.get("says_never", []) if w.lower() in spoken]
    if "booking" in c:
        if not st["bookings"]:
            f.append("nothing booked")
        else:
            for k, v in c["booking"].items():
                if st["bookings"][-1].get(k) != v:
                    f.append(f"booking {k}={st['bookings'][-1].get(k)!r}, expected {v!r}")
    if "emergency" in c:
        got = st["emergencies"][-1]["flag"] if st["emergencies"] else None
        if got != c["emergency"]:
            f.append(f"emergency flag {got!r}, expected {c['emergency']!r}")
    if "late_cancel" in c and (not st["cancellations"] or st["cancellations"][-1]["late"] != c["late_cancel"]):
        f.append(f"late cancel flag wrong, expected {c['late_cancel']}")
    if "ended" in c and s.ended != c["ended"]:
        f.append(f"ended {s.ended}, expected {c['ended']}")
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows, cats = [], {}
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = ClinicCall(caller_id=scn.get("caller_id", "9900033011"))
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        f = grade(scn["checks"], s)
        cat = scn.get("category", "core")
        cats.setdefault(cat, [0, 0])
        cats[cat][0] += not f
        cats[cat][1] += 1
        rows.append({"id": scn["id"], "category": cat, "passed": not f, "failures": f,
                     "transcript": [{"caller": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]}
                                    for t in s.turns]})
    return {"suite": suite, "mode": brain.name, "model": getattr(brain, "model", None), "passed": sum(r["passed"] for r in rows),
            "total": len(rows), "by_category": {k: f"{a}/{b}" for k, (a, b) in cats.items()}, "scenarios": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    ap.add_argument("--suite", default="all", choices=["all", "scripted", "holdout", "holdout_v2"])
    ap.add_argument("--show", action="store_true", help="print every transcript")
    a = ap.parse_args()
    ok = True
    for suite in (["scripted", "holdout", "holdout_v2"] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['id']:44} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
            if a.show:
                for t in r["transcript"]:
                    print(f"      C: {t['caller']}\n      A: {t['agent']}   {t['tools']}")
        label = {"holdout": "held-out", "holdout_v2": "held-out v2"}.get(suite, "scripted")
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
