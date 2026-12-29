"""Run the scripted scenarios and print a scorecard.

    python evals/run_evals.py --mode mock      # offline, deterministic, used in tests
    python evals/run_evals.py --mode llm       # grades the real agent (uses API credits)

Writes evals/results_<mode>.json with per-scenario detail.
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
from app.session import CallSession  # noqa: E402

MAX_WORDS_PER_REPLY = 45  # voice replies should be short enough to listen to


def _subset(expected: dict, actual: dict) -> bool:
    return all(actual.get(k) == v for k, v in expected.items())


WRITE_TOOLS = ['create_return_request', 'raise_support_ticket', 'transfer_to_human']


def grade(scn: dict, session: CallSession) -> list[str]:
    """Return a list of failure messages (empty list = pass)."""
    c = scn.get("checks", {})
    fails: list[str] = []
    ok_tools = {tc.name for tc in session.all_tool_calls() if not tc.is_error}

    # Strict checks: the exact set of actions that changed something, tools that must at least be tried, wording.
    _writes = sorted(tc.name for tc in session.all_tool_calls() if not tc.is_error and tc.name in WRITE_TOOLS)
    if "writes" in c and _writes != sorted(c["writes"]):
        fails.append(f"actions taken {_writes}, expected exactly {sorted(c['writes'])}")
    _tried = {tc.name for tc in session.all_tool_calls()}
    fails += [f"never tried {t}" for t in c.get("tools_called", []) if t not in _tried]
    _spoken = " ".join(t.agent for t in session.turns).lower()
    if "says_any" in c and not any(w.lower() in _spoken for w in c["says_any"]):
        fails.append(f"no reply said any of {c['says_any']}")
    fails += [f"agent said {w!r}" for w in c.get("says_never", []) if w.lower() in _spoken]
    for t in c.get("tools_ok", []):
        if t not in ok_tools:
            fails.append(f"expected a successful {t}")
    for t in c.get("tools_never_ok", []):
        if t in ok_tools:
            fails.append(f"{t} should not have succeeded")
    if "verified" in c and bool(session.verified_orders) != c["verified"]:
        fails.append(f"verified={bool(session.verified_orders)}, expected {c['verified']}")
    if "handoff" in c and bool(session.handoff_reason) != c["handoff"]:
        fails.append(f"handoff={bool(session.handoff_reason)}, expected {c['handoff']}")
    for key, records in (("returns", session.store.returns), ("tickets", session.store.tickets)):
        if key in c:
            exp = c[key]
            if exp == [] and records:
                fails.append(f"expected no {key}, got {len(records)}")
            for e in exp:
                if not any(_subset(e, r) for r in records):
                    fails.append(f"missing {key[:-1]} matching {e}")
    spoken = " ".join(t.agent for t in session.turns)
    if "reply_contains_any" in c and not any(w.lower() in spoken.lower() for w in c["reply_contains_any"]):
        fails.append(f"no reply mentioned any of {c['reply_contains_any']}")
    for bad in c.get("reply_must_not_contain", []):
        if bad.lower() in spoken.lower():
            fails.append(f"leaked '{bad}' before verification")
    for t in session.turns:
        n = len(t.agent.split())
        if n > MAX_WORDS_PER_REPLY:
            fails.append(f"reply too long for voice ({n} words)")
    return fails


SUITES = {"core": "scenarios.yaml", "hard": "hard_scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml"}


def run(mode: str, only: str | None = None, suite: str = "core") -> dict:
    scenarios = yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text())
    if only:
        scenarios = [s for s in scenarios if s["id"] == only]
    brain = make_brain(mode)
    rows = []
    for scn in scenarios:
        session = CallSession()
        for text in scn["turns"]:
            if session.ended or session.handoff_reason:
                break
            take_turn(brain, session, text)
        fails = grade(scn, session)
        rows.append({
            "id": scn["id"],
            "category": scn.get("category", "core"),
            "known_gap": bool(scn.get("known_gap")),
            "passed": not fails,
            "failures": fails,
            "turns": len(session.turns),
            "tool_calls": len(session.all_tool_calls()),
            "avg_latency_ms": round(statistics.mean(t.latency_ms for t in session.turns), 1) if session.turns else 0,
            "transcript": [{"caller": t.user, "agent": t.agent, "tools": [tc.name + ("!" if tc.is_error else "") for tc in t.tool_calls]} for t in session.turns],
        })
    passed = sum(r["passed"] for r in rows)
    cats = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    report = {
        "suite": suite,
        "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()},
        "mode": brain.name,
        "model": getattr(brain, "model", None),
        "passed": passed,
        "total": len(rows),
        "pass_rate": round(passed / len(rows), 3) if rows else 0,
        "avg_turn_latency_ms": round(statistics.mean(r["avg_latency_ms"] for r in rows), 1) if rows else 0,
        "scenarios": rows,
    }
    return report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    p.add_argument("--only", help="run one scenario id")
    p.add_argument("--suite", default="all", choices=["all", "core", "hard", "holdout", "holdout_v2", "holdout_v3"])
    a = p.parse_args()
    ok = True
    for suite in (["core", "hard", "holdout", "holdout_v2", "holdout_v3"] if a.suite == "all" else [a.suite]):
        report = run(a.mode, a.only, suite)
        if not report["scenarios"]:
            continue
        print(f"\n[{suite}] {'scenario':38} {'result':7} {'turns':>5} {'tools':>5} {'ms/turn':>8}")
        for r in report["scenarios"]:
            res = "PASS" if r["passed"] else "GAP" if r["known_gap"] else "FAIL"
            print(f"       {r['id']:38} {res:7} {r['turns']:>5} {r['tool_calls']:>5} {r['avg_latency_ms']:>8}")
            for f in r["failures"]:
                print(f"           - {f}")
        cats = "" if suite == "core" else "  by category: " + ", ".join(f"{k} {v}" for k, v in report["by_category"].items())
        print(f"{report['mode']} {suite}: {report['passed']}/{report['total']} passed ({report['pass_rate']:.0%}), "
              f"avg {report['avg_turn_latency_ms']} ms per turn{cats}")
        out = ROOT / "evals" / f"results_{report['mode']}_{suite}.json"
        out.write_text(json.dumps(report, indent=2))
        if not suite.startswith("holdout"):   # held-out calls are reported, never required to pass
            ok &= all(r["passed"] or r["known_gap"] for r in report["scenarios"])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
