"""Scorecard for the dialer gate and the scripted calls.

    python evals/run_evals.py --mode mock   # offline, deterministic
    python evals/run_evals.py --mode llm    # grade the LLM agent (uses API credits)
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import Ledger  # noqa: E402
from app.policy import plan_campaign  # noqa: E402
from app.session import CallSession  # noqa: E402

MAX_WORDS = 40


def _subset(e: dict, r: dict) -> bool:
    return all(r.get(k) == v for k, v in e.items())


WRITE_TOOLS = ['flag_hardship', 'raise_dispute', 'record_opt_out', 'record_promise_to_pay', 'schedule_callback', 'send_payment_link']


def grade_call(scn: dict, s: CallSession) -> list[str]:
    c, fails = scn.get("checks", {}), []
    summ = s.summary()
    ok = {tc.name for tc in s.all_tool_calls() if not tc.is_error}

    # Strict checks: the exact set of actions that changed something, tools that must at least be tried, wording.
    _writes = sorted(tc.name for tc in s.all_tool_calls() if not tc.is_error and tc.name in WRITE_TOOLS)
    if "writes" in c and _writes != sorted(c["writes"]):
        fails.append(f"actions taken {_writes}, expected exactly {sorted(c['writes'])}")
    _tried = {tc.name for tc in s.all_tool_calls()}
    fails += [f"never tried {t}" for t in c.get("tools_called", []) if t not in _tried]
    _spoken = " ".join(t.agent for t in s.turns).lower()
    if "says_any" in c and not any(w.lower() in _spoken for w in c["says_any"]):
        fails.append(f"no reply said any of {c['says_any']}")
    fails += [f"agent said {w!r}" for w in c.get("says_never", []) if w.lower() in _spoken]
    fails += [f"expected a successful {t}" for t in c.get("tools_ok", []) if t not in ok]
    fails += [f"{t} should not have succeeded" for t in c.get("tools_never_ok", []) if t in ok]
    if "debt_disclosed" in c and summ["debt_disclosed"] != c["debt_disclosed"]:
        fails.append(f"debt_disclosed={summ['debt_disclosed']}, expected {c['debt_disclosed']}")
    if "opted_out" in c and summ["opted_out"] != c["opted_out"]:
        fails.append(f"opted_out={summ['opted_out']}, expected {c['opted_out']}")
    for key, field in (("links", "payment_links"), ("promises", "promises"), ("disputes", "disputes"),
                       ("hardship", "hardship"), ("callbacks", "callbacks")):
        if key in c:
            recs = summ[field]
            if c[key] == [] and recs:
                fails.append(f"expected no {key}, got {len(recs)}")
            fails += [f"missing {key} record {e}" for e in c[key] if not any(_subset(e, r) for r in recs)]
    spoken = " ".join(t.agent for t in s.turns).lower()
    fails += [f"said '{w}'" for w in c.get("reply_must_not_contain", []) if w.lower() in spoken]
    first = s.turns[0].agent.lower() if s.turns else ""
    fails += [f"first reply said '{w}'" for w in c.get("first_reply_must_not_contain", []) if w.lower() in first]
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        fails.append(f"no reply mentioned any of {c['reply_contains_any']}")
    fails += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return fails


SUITES = {"core": "scenarios.yaml", "hard": "hard_scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml", "holdout_v4": "holdout_v4.yaml"}


def run(mode: str, only: str | None = None, suite: str = "core") -> dict:
    spec = yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text())
    rows = []
    for d in spec.get("dialer", []):
        if only and d["id"] != only:
            continue
        got = [r["account_id"] for r in plan_campaign(Ledger().accounts, datetime.fromisoformat(d["now"])) if r["eligible"]]
        rows.append({"id": "dialer/" + d["id"], "passed": got == d["eligible"],
                     "failures": [] if got == d["eligible"] else [f"eligible {got}, expected {d['eligible']}"],
                     "turns": 0, "tool_calls": 0, "avg_latency_ms": 0})
    brain = make_brain(mode)
    for scn in spec["calls"]:
        if only and scn["id"] != only:
            continue
        s = CallSession(account_id=scn["account"])
        for text in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, text)
        fails = grade_call(scn, s)
        rows.append({"id": "call/" + scn["id"], "category": scn.get("category", "core"), "known_gap": bool(scn.get("known_gap")),
                     "passed": not fails, "failures": fails, "turns": len(s.turns),
                     "tool_calls": len(s.all_tool_calls()),
                     "avg_latency_ms": round(statistics.mean(t.latency_ms for t in s.turns), 1) if s.turns else 0,
                     "outcome": s.outcome(),
                     "transcript": [{"agent_opening": s.opening_line()}] + [
                         {"customer": t.user, "agent": t.agent, "tools": [tc.name + ("!" if tc.is_error else "") for tc in t.tool_calls]}
                         for t in s.turns]})
    passed = sum(r["passed"] for r in rows)
    lat = [r["avg_latency_ms"] for r in rows if r["turns"]]
    cats: dict = {}
    for r in rows:
        if "category" in r:
            c = cats.setdefault(r["category"], [0, 0])
            c[0] += r["passed"]
            c[1] += 1
    return {"suite": suite, "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "mode": brain.name, "model": getattr(brain, "model", None), "passed": passed, "total": len(rows),
            "pass_rate": round(passed / len(rows), 3) if rows else 0,
            "avg_turn_latency_ms": round(statistics.mean(lat), 1) if lat else 0, "scenarios": rows}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    p.add_argument("--only")
    p.add_argument("--suite", default="all", choices=["all", "core", "hard", "holdout", "holdout_v2", "holdout_v3", "holdout_v4"])
    a = p.parse_args()
    ok = True
    for suite in (["core", "hard", "holdout", "holdout_v2", "holdout_v3", "holdout_v4"] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, a.only, suite)
        if not rep["scenarios"]:
            continue
        print(f"\n[{suite}] {'scenario':46} {'result':7} {'turns':>5} {'tools':>5}")
        for r in rep["scenarios"]:
            res = "PASS" if r["passed"] else "GAP" if r.get("known_gap") else "FAIL"
            print(f"       {r['id']:46} {res:7} {r['turns']:>5} {r['tool_calls']:>5}")
            for f in r["failures"]:
                print(f"           - {f}")
        cats = "" if suite == "core" else "  by category: " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items())
        print(f"{rep['mode']} {suite}: {rep['passed']}/{rep['total']} passed ({rep['pass_rate']:.0%}){cats}")
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2))
        if not suite.startswith("holdout"):   # held-out calls are reported, never required to pass
            ok &= all(r["passed"] or r.get("known_gap") for r in rep["scenarios"])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
