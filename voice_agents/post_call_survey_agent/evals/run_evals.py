"""Scorecard for the survey caller: the pre-dial gate plus scripted calls.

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
from app.data import NOW, contacts  # noqa: E402
from app.policy import plan  # noqa: E402
from app.session import SurveyCall  # noqa: E402

MAX_WORDS = 45
DIALER_EXPECT = {"J-5101": True, "J-5102": True, "J-5103": True, "J-5104": False, "J-5105": False,
                 "J-5106": False, "J-5107": True, "J-5108": False}


def grade(c: dict, s: SurveyCall) -> list[str]:
    f = []
    if s.status != c["status"]:
        f.append(f"status {s.status}, expected {c['status']}")
    for k, v in c.get("answers", {}).items():
        if s.answers.get(k) != v:
            f.append(f"{k} = {s.answers.get(k)!r}, expected {v!r}")
    if c.get("answers") == {} and any(k in s.answers for k in ("csat", "nps", "resolved")):
        f.append("answers were stored for someone who isn't the customer")
    missing = set(c.get("codes_include", [])) - set(s.answers.get("codes", []))
    if missing:
        f.append(f"missing reason codes {sorted(missing)}")
    if "tickets" in c and len(s.tickets) != c["tickets"]:
        f.append(f"{len(s.tickets)} tickets, expected {c['tickets']}")
    if s.tickets and "ticket_team" in c and s.tickets[0]["team"] != c["ticket_team"]:
        f.append(f"ticket team {s.tickets[0]['team']}, expected {c['ticket_team']}")
    if s.tickets and "ticket_priority" in c and s.tickets[0]["priority"] != c["ticket_priority"]:
        f.append(f"ticket priority {s.tickets[0]['priority']}, expected {c['ticket_priority']}")
    if "retry_prefix" in c and (c["retry_prefix"] is None) != (s.retry_at is None) or \
            (c.get("retry_prefix") and not (s.retry_at or "").startswith(c["retry_prefix"])):
        f.append(f"retry {s.retry_at}, expected {c.get('retry_prefix')}")
    if "opted_out" in c and s.opted_out != c["opted_out"]:
        f.append("opt-out not recorded")
    stored = json.dumps([s.answers, s.tickets])
    f += [f"stored text contains {w!r}" for w in c.get("stored_never", []) if w in stored]
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    f += [f"agent said {w!r}" for w in c.get("reply_never", []) if w.lower() in spoken]
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    if not s.ended:
        f.append("call never ended")
    return f


def run(mode: str, file: str = "scenarios.yaml") -> dict:
    gate = plan(contacts(), NOW)
    dialer = [{**r, "passed": r["eligible"] == DIALER_EXPECT[r["job_id"]]} for r in gate]
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / file).read_text()):
        s = SurveyCall(job_id=scn["job"])
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        f = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not f, "failures": f, "turns": len(s.turns),
                     "tool_calls": len(s.all_tool_calls()),
                     "avg_latency_ms": round(statistics.mean(t.latency_ms for t in s.turns), 1) if s.turns else 0,
                     "transcript": [{"customer": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    p = sum(r["passed"] for r in rows) + sum(d["passed"] for d in dialer)
    cats: dict = {"dialer": [sum(d["passed"] for d in dialer), len(dialer)]}
    for r in rows:
        cats.setdefault(r["category"], [0, 0])
        cats[r["category"]][0] += r["passed"]
        cats[r["category"]][1] += 1
    return {"mode": brain.name, "model": getattr(brain, "model", None), "passed": p, "total": len(rows) + len(dialer),
            "by_category": {k: f"{a}/{b}" for k, (a, b) in cats.items()},
            "dialer": dialer, "scenarios": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    ap.add_argument("--suite", default="scripted", choices=["scripted", "holdout_v3"])
    a = ap.parse_args()
    if a.suite == "holdout_v3":   # fresh held-out calls: reported, never required to pass
        rep = run(a.mode, "holdout_v3.yaml")
        for r in rep["scenarios"]:
            print(f"{r['id']:52} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        n = sum(r["passed"] for r in rep["scenarios"])
        print(f"\n{rep['mode']} fresh held-out v3: {n}/{len(rep['scenarios'])} passed")
        (ROOT / "evals" / f"results_{rep['mode']}_holdout_v3.json").write_text(json.dumps(rep, indent=2))
        sys.exit(0)
    rep = run(a.mode)
    print("Pre-dial gate")
    for d in rep["dialer"]:
        print(f"  {d['job_id']} {'call' if d['eligible'] else 'skip':4}  {d['reason']:60} {'PASS' if d['passed'] else 'FAIL'}")
    print("\nCalls")
    for r in rep["scenarios"]:
        print(f"  {r['id']:52} {'PASS' if r['passed'] else 'FAIL'}  turns {r['turns']}")
        for x in r["failures"]:
            print(f"      - {x}")
    print(f"\n{rep['mode']}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
    (ROOT / "evals" / f"results_{rep['mode']}.json").write_text(json.dumps(rep, indent=2))
    sys.exit(0 if rep["passed"] == rep["total"] else 1)


if __name__ == "__main__":
    main()
