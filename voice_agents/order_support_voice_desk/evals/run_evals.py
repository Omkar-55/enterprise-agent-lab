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


def grade(scn: dict, session: CallSession) -> list[str]:
    """Return a list of failure messages (empty list = pass)."""
    c = scn.get("checks", {})
    fails: list[str] = []
    ok_tools = {tc.name for tc in session.all_tool_calls() if not tc.is_error}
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
    for bad in c.get("reply_must_not_contain", []):
        if bad.lower() in spoken.lower():
            fails.append(f"leaked '{bad}' before verification")
    for t in session.turns:
        n = len(t.agent.split())
        if n > MAX_WORDS_PER_REPLY:
            fails.append(f"reply too long for voice ({n} words)")
    return fails


def run(mode: str, only: str | None = None) -> dict:
    scenarios = yaml.safe_load((ROOT / "evals" / "scenarios.yaml").read_text())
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
            "passed": not fails,
            "failures": fails,
            "turns": len(session.turns),
            "tool_calls": len(session.all_tool_calls()),
            "avg_latency_ms": round(statistics.mean(t.latency_ms for t in session.turns), 1) if session.turns else 0,
            "transcript": [{"caller": t.user, "agent": t.agent, "tools": [tc.name + ("!" if tc.is_error else "") for tc in t.tool_calls]} for t in session.turns],
        })
    passed = sum(r["passed"] for r in rows)
    report = {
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
    a = p.parse_args()
    report = run(a.mode, a.only)
    print(f"\n{'scenario':38} {'result':7} {'turns':>5} {'tools':>5} {'ms/turn':>8}")
    for r in report["scenarios"]:
        print(f"{r['id']:38} {'PASS' if r['passed'] else 'FAIL':7} {r['turns']:>5} {r['tool_calls']:>5} {r['avg_latency_ms']:>8}")
        for f in r["failures"]:
            print(f"    - {f}")
    print(f"\n{report['mode']}: {report['passed']}/{report['total']} passed ({report['pass_rate']:.0%}), "
          f"avg {report['avg_turn_latency_ms']} ms per turn")
    out = ROOT / "evals" / f"results_{report['mode']}.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"details: {out.relative_to(ROOT)}")
    sys.exit(0 if report["passed"] == report["total"] else 1)


if __name__ == "__main__":
    main()
