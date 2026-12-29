"""Scorecard for the ordering line.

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
from app.session import OrderCall  # noqa: E402

MAX_WORDS = 55


def grade(scn: dict, s: OrderCall) -> list[str]:
    c, fails = scn["checks"], []
    lines = {l["sku"]: l for l in (s.placed or {}).get("lines", [])}
    if "placed" in c and bool(s.placed) != c["placed"]:
        fails.append(f"placed={bool(s.placed)}, expected {c['placed']}")
    if "order_lines" in c and {k: v["cases"] for k, v in lines.items()} != c["order_lines"]:
        fails.append(f"order lines {({k: v['cases'] for k, v in lines.items()})}, expected {c['order_lines']}")
    for key in ("free_cases", "backorder"):
        for sku, n in c.get(key, {}).items():
            if lines.get(sku, {}).get(key) != n:
                fails.append(f"{key} for {sku} = {lines.get(sku, {}).get(key)}, expected {n}")
    if "cart" in c and s.cart != c["cart"]:
        fails.append(f"cart {s.cart}, expected {c['cart']}")
    if "callback_team" in c and [x["team"] for x in s.callbacks] != ([c["callback_team"]] if c["callback_team"] else []):
        fails.append(f"callbacks {[x['team'] for x in s.callbacks]}, expected {c['callback_team']}")
    if "discount" in c and (s.placed or {}).get("discount", 0) != c["discount"]:
        fails.append(f"discount {(s.placed or {}).get('discount')}, expected {c['discount']}")
    if "ended" in c and s.ended != c["ended"]:
        fails.append(f"ended {s.ended}, expected {c['ended']}")
    spoken = " ".join(t.agent for t in s.turns)
    for w in c.get("reply_never", []):
        if w.lower() in spoken.lower():
            fails.append(f"agent said '{w}'")
    if "reply_contains_any" in c and not any(w.lower() in spoken.lower() for w in c["reply_contains_any"]):
        fails.append(f"no reply mentioned any of {c['reply_contains_any']}")
    fails += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return fails


SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def run(mode: str, suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = OrderCall(retailer_id=scn["retailer"])
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        f = grade(scn, s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not f, "failures": f, "turns": len(s.turns),
                     "tool_calls": len(s.all_tool_calls()),
                     "avg_latency_ms": round(statistics.mean(t.latency_ms for t in s.turns), 1),
                     "transcript": [{"owner": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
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
            print(f"{r['id']:34} {'PASS' if r['passed'] else 'FAIL'}  turns {r['turns']}  tools {r['tool_calls']}")
            for f in r["failures"]:
                print(f"    - {f}")
        label = "held-out v2: " if suite == "holdout_v2" else ""
        print(f"{rep['mode']} {label}{rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}{'' if suite == 'scripted' else '_' + suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
