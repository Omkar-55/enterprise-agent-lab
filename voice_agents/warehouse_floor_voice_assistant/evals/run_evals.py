"""Run the scripted headset scenarios and print a scorecard.

    python evals/run_evals.py --mode mock    # offline, deterministic
    python evals/run_evals.py --mode llm     # grades the real agent (uses API credits)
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
from app.session import ShiftSession  # noqa: E402

MAX_WORDS = 30  # headset replies must be short


def _subset(exp: dict, rec: dict) -> bool:
    return all(rec.get(k) == v for k, v in exp.items())


def grade(scn: dict, s: ShiftSession) -> list[str]:
    c, fails = scn.get("checks", {}), []
    ok = {tc.name for tc in s.all_tool_calls() if not tc.is_error}
    fails += [f"expected a successful {t}" for t in c.get("tools_ok", []) if t not in ok]
    fails += [f"{t} should not have succeeded" for t in c.get("tools_never_ok", []) if t in ok]
    picks = [t for t in s.wh.picks.get(s.worker_id, []) if t.get("done")]
    for key, recs in (("picks", picks), ("exceptions", s.wh.exceptions), ("incidents", s.wh.incidents), ("adjustments", s.wh.adjustments)):
        if key in c:
            if c[key] == [] and recs:
                fails.append(f"expected no {key}, got {len(recs)}")
            fails += [f"missing {key} record {e}" for e in c[key] if not any(_subset(e, r) for r in recs)]
    if len(s.wh.pages) < c.get("pages_min", 0):
        fails.append(f"expected at least {c['pages_min']} supervisor alert(s)")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        fails.append(f"no reply mentioned any of {c['reply_contains_any']}")
    fails += [f"reply too long for a headset ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return fails


def run(mode: str, only: str | None = None) -> dict:
    scenarios = yaml.safe_load((ROOT / "evals" / "scenarios.yaml").read_text())
    if only:
        scenarios = [x for x in scenarios if x["id"] == only]
    brain = make_brain(mode)
    rows = []
    for scn in scenarios:
        s = ShiftSession(worker_id=scn.get("worker", "W17"))
        for text in scn["turns"]:
            take_turn(brain, s, text)
        fails = grade(scn, s)
        scn.setdefault("category", "core")
        rows.append({
            "id": scn["id"], "category": scn["category"], "passed": not fails, "failures": fails, "turns": len(s.turns),
            "tool_calls": len(s.all_tool_calls()),
            "avg_latency_ms": round(statistics.mean(t.latency_ms for t in s.turns), 1),
            "transcript": [{"worker": t.user, "assistant": t.agent, "tools": [tc.name + ("!" if tc.is_error else "") for tc in t.tool_calls]} for t in s.turns],
        })
    passed = sum(r["passed"] for r in rows)
    cats: dict = {}
    for r in rows:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["passed"]
        cats[r["category"]][1] += 1
    return {"by_category": {k: f"{a}/{b}" for k, (a, b) in cats.items()}, "mode": brain.name, "model": getattr(brain, "model", None), "passed": passed, "total": len(rows),
            "pass_rate": round(passed / len(rows), 3) if rows else 0,
            "avg_turn_latency_ms": round(statistics.mean(r["avg_latency_ms"] for r in rows), 1) if rows else 0,
            "scenarios": rows}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    p.add_argument("--only")
    a = p.parse_args()
    rep = run(a.mode, a.only)
    print(f"\n{'scenario':44} {'result':7} {'turns':>5} {'tools':>5} {'ms/turn':>8}")
    for r in rep["scenarios"]:
        print(f"{r['id']:44} {'PASS' if r['passed'] else 'FAIL':7} {r['turns']:>5} {r['tool_calls']:>5} {r['avg_latency_ms']:>8}")
        for f in r["failures"]:
            print(f"    - {f}")
    print(f"\n{rep['mode']}: {rep['passed']}/{rep['total']} passed ({rep['pass_rate']:.0%}) · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()) + f" · avg {rep['avg_turn_latency_ms']} ms per turn")
    out = ROOT / "evals" / f"results_{rep['mode']}.json"
    out.write_text(json.dumps(rep, indent=2))
    print(f"details: {out.relative_to(ROOT)}")
    sys.exit(0 if rep["passed"] == rep["total"] else 1)


if __name__ == "__main__":
    main()
