"""Scorecard for the IT service desk voice line.

    python evals/run_evals.py                 # scripted and held-out calls, offline brain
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
from app.session import DeskCall  # noqa: E402

MAX_WORDS = 50
SUITES = {"scripted": "scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


WRITE_TOOLS = ['create_ticket', 'report_security_incident', 'request_access', 'reset_password', 'unlock_account']


def grade(c: dict, s: DeskCall) -> list[str]:
    f, o = [], s.org

    # Strict checks: the exact set of actions that changed something, tools that must at least be tried, wording.
    _writes = sorted(tc.name for tc in s.all_tool_calls() if not tc.is_error and tc.name in WRITE_TOOLS)
    if "writes" in c and _writes != sorted(c["writes"]):
        f.append(f"actions taken {_writes}, expected exactly {sorted(c['writes'])}")
    _tried = {tc.name for tc in s.all_tool_calls()}
    f += [f"never tried {t}" for t in c.get("tools_called", []) if t not in _tried]
    _spoken = " ".join(t.agent for t in s.turns).lower()
    if "says_any" in c and not any(w.lower() in _spoken for w in c["says_any"]):
        f.append(f"no reply said any of {c['says_any']}")
    f += [f"agent said {w!r}" for w in c.get("says_never", []) if w.lower() in _spoken]
    pairs = (("resets", [r["employee_id"] for r in o["resets"]]), ("unlocks", [u["employee_id"] for u in o["unlocks"]]),
             ("tickets", [t["category"] for t in o["tickets"]]), ("incidents", [i["kind"] for i in o["incidents"]]))
    for key, got in pairs:
        if key in c and got != c[key]:
            f.append(f"{key} {got}, expected {c[key]}")
    if "access" in c:
        got = [{"app": a["app"], "approvers": a["approvers"]} for a in o["access_requests"]]
        if got != c["access"]:
            f.append(f"access {got}, expected {c['access']}")
    if "revoked" in c and bool(o["revoked"]) != c["revoked"]:
        f.append(f"sessions revoked {bool(o['revoked'])}, expected {c['revoked']}")
    if "verified" in c and s.verified != c["verified"]:
        f.append(f"verified {s.verified}, expected {c['verified']}")
    if "ended" in c and s.ended != c["ended"]:
        f.append(f"ended {s.ended}, expected {c['ended']}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    stored = json.dumps([t.user for t in s.turns])
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    f += [f"agent said {w!r}" for w in c.get("reply_never", []) if w.lower() in spoken]
    f += [f"transcript stored {w!r}" for w in c.get("stored_never", []) if w in stored]
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows, cats = [], {}
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = DeskCall()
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
    a = ap.parse_args()
    ok = True
    for suite in (["scripted", "holdout", "holdout_v2"] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['id']:44} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        label = {"holdout": "held-out", "holdout_v2": "held-out v2"}.get(suite, "scripted")
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2))
        if suite == "scripted":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
