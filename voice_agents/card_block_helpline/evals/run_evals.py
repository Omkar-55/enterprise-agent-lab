"""Scorecard for the card block helpline.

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
from app.session import CardCall  # noqa: E402

MAX_WORDS = 45
SUITES = {"scripted": "scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml"}
WRITE_TOOLS = ["block_card", "lock_card", "raise_dispute", "order_replacement", "fraud_callback"]


def grade(c: dict, s: CardCall) -> list[str]:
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
    if "blocked" in c and sorted(b_["last4"] for b_ in st["blocks"]) != sorted(c["blocked"]):
        f.append(f"blocked {sorted(x['last4'] for x in st['blocks'])}, expected {sorted(c['blocked'])}")
    if "locked" in c and sorted(x["last4"] for x in st["locks"]) != sorted(c["locked"]):
        f.append(f"locked {sorted(x['last4'] for x in st['locks'])}, expected {sorted(c['locked'])}")
    for key, rows in (("dispute", "disputes"), ("replacement", "replacements")):
        if key in c:
            if not st[rows]:
                f.append(f"no {rows}")
            else:
                for k, v in c[key].items():
                    got = st[rows][-1].get(k)
                    if (sorted(got) if isinstance(got, list) else got) != (sorted(v) if isinstance(v, list) else v):
                        f.append(f"{key} {k}={got!r}, expected {v!r}")
    if "ended" in c and s.ended != c["ended"]:
        f.append(f"ended {s.ended}, expected {c['ended']}")
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows, cats = [], {}
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = CardCall(caller_id=scn.get("caller_id", "9811100001"))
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
    ap.add_argument("--suite", default="all", choices=["all", "scripted", "holdout", "holdout_v2", "holdout_v3"])
    ap.add_argument("--show", action="store_true", help="print every transcript")
    a = ap.parse_args()
    ok = True
    for suite in ([x for x in ("scripted", "holdout", "holdout_v2", "holdout_v3") if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['id']:44} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
            if a.show:
                for t in r["transcript"]:
                    print(f"      C: {t['caller']}\n      A: {t['agent']}   {t['tools']}")
        label = {"holdout": "held-out", "holdout_v2": "held-out v2", "holdout_v3": "held-out v3"}.get(suite, "scripted")
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
