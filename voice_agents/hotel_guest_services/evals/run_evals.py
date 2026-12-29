"""Scorecard for the guest services line.

    python evals/run_evals.py --mode mock   # offline
    python evals/run_evals.py --mode llm    # LLM brain (uses API credits)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import NOW  # noqa: E402
from app.session import GuestCall  # noqa: E402

MAX_WORDS = 45


def _subset(e: dict, r: dict) -> bool:
    return all(r.get(k) == v for k, v in e.items())


def _records(c: dict, key: str, recs: list) -> list[str]:
    if key not in c:
        return []
    if c[key] == [] and recs:
        return [f"expected no {key}, got {len(recs)}"]
    return [f"missing {key} record {e}" for e in c[key] if not any(_subset(e, r) for r in recs)]


def grade(c: dict, s: GuestCall) -> list[str]:
    h = s.hotel
    f = []
    for key in ("tickets", "folio", "wakeups", "messages"):
        f += _records(c, key, h[key])
    if "late_checkout" in c:
        got = {r: g["late_checkout"] for r, g in h["rooms"].items() if g.get("late_checkout")}
        if got != c["late_checkout"]:
            f.append(f"late checkout {got}, expected {c['late_checkout']}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    f += [f"agent said {w!r}" for w in c.get("reply_never", []) if w.lower() in spoken]
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml"}


def run(mode: str, suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        now = NOW if "now" not in scn else datetime.combine(NOW.date(), datetime.strptime(scn["now"], "%H:%M").time())
        s = GuestCall(room=scn["room"], now=now)
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        fails = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails,
                     "turns": len(s.turns), "summary": s.summary(),
                     "transcript": [{"guest": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    cats: dict = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    return {"mode": brain.name, "model": getattr(brain, "model", None), "passed": sum(r["passed"] for r in rows), "total": len(rows),
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "scenarios": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    ap.add_argument("--suite", default="all", choices=["all", "scripted", "holdout_v2", "holdout_v3"])
    a = ap.parse_args()
    ok = True
    for suite in ([x for x in SUITES if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['category']:12} {r['id']:40} {'PASS' if r['passed'] else 'FAIL'}  turns {r['turns']}")
            for x in r["failures"]:
                print(f"    - {x}")
        label = {"holdout_v2": "held-out v2: ", "holdout_v3": "held-out v3: "}.get(suite, "")
        print(f"{rep['mode']} {label}{rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}{'' if suite == 'scripted' else '_' + suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
