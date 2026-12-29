"""Scorecard for the warm handover desk.

    python evals/run_evals.py                 # scripted and held-out calls, offline brain
    python evals/run_evals.py --mode llm      # LLM brain for the caller side (uses API credits)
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

from app.brains import colleague_turn, make_brain, take_turn  # noqa: E402
from app.session import HandoverCall  # noqa: E402

MAX_WORDS = 60
SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def grade(c: dict, s: HandoverCall) -> list[str]:
    f, st = [], s.st
    h = st["handover"] or {}
    brief = h.get("brief", "")
    if "verified" in c and bool(st["verified"]) != c["verified"]:
        f.append(f"verified {st['verified']}, expected {c['verified']}")
    if "issue" in c and (st["issue"] or {}).get("category") != c["issue"]:
        f.append(f"issue {(st['issue'] or {}).get('category')}, expected {c['issue']}")
    if "outcome" in c and st["outcome"] != c["outcome"]:
        f.append(f"outcome {st['outcome']}, expected {c['outcome']}")
    if "callback" in c and st["callback"] != c["callback"]:
        f.append(f"callback {st['callback']}, expected {c['callback']}")
    if "handover" in c and c["handover"] is None and st["handover"]:
        f.append("briefed a colleague, expected no handover")
    f += [f"brief lacks {w!r}" for w in c.get("brief_has", []) if w.lower() not in brief.lower()]
    f += [f"brief contains {w!r}" for w in c.get("brief_never", []) if w.lower() in brief.lower()]
    whisper = " ".join(t.agent for t in s.turns if t.channel == "colleague").lower()
    f += [f"colleague wasn't told {w!r}" for w in c.get("whisper_has", []) if w.lower() not in whisper]
    caller = " ".join(t.agent for t in s.turns if t.channel != "colleague").lower()
    f += [f"caller never heard {w!r}" for w in c.get("says_all", []) if w.lower() not in caller]
    f += [f"caller heard {w!r}" for w in c.get("says_never", []) if w.lower() in caller]
    qa = json.dumps(st["colleague_qa"]).lower()
    f += [f"answer not passed on: {w!r}" for w in c.get("colleague_qa", []) if w.lower() not in qa]
    f += [f"reply over {MAX_WORDS} words" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def play(brain, turns: list) -> HandoverCall:
    s = HandoverCall()
    for t in turns:
        if s.ended:
            break
        if isinstance(t, dict):
            colleague_turn(s, t["colleague"])
        else:
            take_turn(brain, s, t)
    return s


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = play(brain, scn["turns"])
        fails = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails,
                     "transcript": [{"channel": t.channel, "heard": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns],
                     "brief": (s.st["handover"] or {}).get("brief"), "outcome": s.st["outcome"]})
    cats: dict[str, list[int]] = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    return {"suite": suite, "mode": brain.name, "passed": sum(r["passed"] for r in rows), "total": len(rows),
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "scenarios": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm"])
    ap.add_argument("--suite", default="all", choices=["all", *SUITES])
    a = ap.parse_args()
    code = 0
    for suite in ([x for x in SUITES if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['category']:12} {r['id']:42} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        print(f"{rep['mode']} {'fresh held-out' if suite == 'holdout_v2' else 'scripted'}: {rep['passed']}/{rep['total']} passed")
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted" and rep["passed"] < rep["total"]:
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
