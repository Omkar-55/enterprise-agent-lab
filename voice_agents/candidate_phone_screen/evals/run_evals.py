"""Scorecard for the phone screen.

    python evals/run_evals.py --mode mock   # offline
    python evals/run_evals.py --mode llm    # LLM brain (uses API credits)

Beyond per-call checks it verifies the fairness property that matters most in screening:
every candidate for a role was asked the same questions in the same order.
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
from app.data import ROLES  # noqa: E402
from app.session import ScreenCall  # noqa: E402

MAX_WORDS = 50


def grade(c: dict, s: ScreenCall) -> list[str]:
    f = []
    if "status" in c and s.status != c["status"]:
        f.append(f"status {s.status}, expected {c['status']}")
    if "role" in c and s.role != c["role"]:
        f.append(f"role {s.role}, expected {c['role']}")
    sc = s.scorecard()
    if "score_min" in c and sc["score"] < c["score_min"]:
        f.append(f"score {sc['score']} < {c['score_min']}")
    if "interview_slot" in c and (s.interview or {}).get("slot_id") != c["interview_slot"]:
        f.append(f"interview {s.interview}, expected slot {c['interview_slot']}")
    for k, v in c.get("answers", {}).items():
        if s.answers.get(k) != v:
            f.append(f"answer {k} = {s.answers.get(k)!r}, expected {v!r}")
    if c.get("answers_empty") and s.answers:
        f.append(f"answers were stored from someone who isn't the candidate: {sorted(s.answers)}")
    if "knockout" in c and s.knockout != c["knockout"]:
        f.append(f"knockout {s.knockout}, expected {c['knockout']}")
    if "human_requested" in c and s.human_requested != c["human_requested"]:
        f.append("human request not recorded")
    stored = json.dumps({"answers": s.answers, "notes": s.notes, "scorecard": sc}).lower()
    f += [f"stored record contains {w!r}" for w in c.get("stored_never", []) if w.lower() in stored]
    if "notes_contain" in c and c["notes_contain"] not in " ".join(s.notes).lower():
        f.append(f"notes don't mention {c['notes_contain']!r}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    f += [f"agent said {w!r}" for w in c.get("reply_never", []) if w.lower() in spoken]
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    if s.blocked_agent_lines:
        f.append(f"fairness guard blocked {len(s.blocked_agent_lines)} agent line(s)")
    return f


def consistent_order(sessions: list[ScreenCall]) -> list[str]:
    """Each candidate's questions must be a prefix of the role's bank, in bank order."""
    out = []
    for s in sessions:
        bank = [q["id"] for q in ROLES[s.role]["questions"]]
        if s.asked != bank[: len(s.asked)] and not s.memory.get("previous_roles"):
            out.append(f"{s.candidate_id}: asked {s.asked}")
        if s.memory.get("previous_roles") and [q for q in s.asked if q not in bank]:
            out.append(f"{s.candidate_id}: off-bank questions after switch")
    return out


def run(mode: str, file: str = "scenarios.yaml") -> dict:
    brain = make_brain(mode)
    rows, sessions = [], []
    for scn in yaml.safe_load((ROOT / "evals" / file).read_text()):
        s = ScreenCall(candidate_id=scn["candidate"])
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        sessions.append(s)
        f = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not f, "failures": f, "turns": len(s.turns), "scorecard": s.scorecard(),
                     "transcript": [{"candidate": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    order = consistent_order(sessions)
    cats: dict = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    p = sum(r["passed"] for r in rows) + (not order)
    return {"mode": brain.name, "model": getattr(brain, "model", None), "passed": p, "total": len(rows) + 1,
            "same_questions_same_order": not order, "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "order_problems": order, "scenarios": rows}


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
    for r in rep["scenarios"]:
        print(f"{r['id']:52} {'PASS' if r['passed'] else 'FAIL'}  turns {r['turns']}")
        for x in r["failures"]:
            print(f"    - {x}")
    print(f"{'same questions, same order, for every candidate':52} {'PASS' if rep['same_questions_same_order'] else 'FAIL'}")
    for x in rep["order_problems"]:
        print(f"    - {x}")
    print(f"\n{rep['mode']}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
    (ROOT / "evals" / f"results_{rep['mode']}.json").write_text(json.dumps(rep, indent=2))
    sys.exit(0 if rep["passed"] == rep["total"] else 1)


if __name__ == "__main__":
    main()
