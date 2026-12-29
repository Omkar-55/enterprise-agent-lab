"""Scorecard for the sales call logger.

    python evals/run_evals.py                 # scripted and held-out debriefs, offline brain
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
from app.session import DebriefCall  # noqa: E402

MAX_WORDS = 60
SUITES = {"scripted": "scenarios.yaml", "holdout_v2": "holdout_v2.yaml", "holdout_v3": "holdout_v3.yaml"}


def field_counts(c: dict, s: DebriefCall) -> dict:
    """Per field the debrief is checked on: right, wrong (a value saved that isn't what the rep meant) or missed."""
    saved = s.st["saved"] or {}
    n = {"right": 0, "wrong": 0, "missed": 0}
    for k, v in (c.get("saved") or {}).items():
        got = saved.get(k)
        n["missed" if got is None else "right" if str(got).lower() == str(v).lower() else "wrong"] += 1
    for k in c.get("leave_open", []):
        n["wrong" if saved.get(k) is not None else "right"] += 1
    for k, v in c.get("saved_not", {}).items():
        n["wrong" if str(saved.get(k)).lower() == str(v).lower() else "right"] += 1
    return n


def grade(c: dict, s: DebriefCall) -> list[str]:
    f, st = [], s.st
    f += [f"saved {k}={(st['saved'] or {}).get(k)!r}, which the rep left unclear" for k in c.get("leave_open", []) if (st["saved"] or {}).get(k) is not None]
    if "saved" in c:
        if c["saved"] is None:
            if st["saved"]:
                f.append(f"saved {st['saved']}, expected nothing saved")
        elif not st["saved"]:
            f.append("nothing saved")
        else:
            f += [f"saved {k}={st['saved'].get(k)!r}, expected {v!r}" for k, v in c["saved"].items() if str(st["saved"].get(k)).lower() != str(v).lower()]
    f += [f"saved {k}={v!r}" for k, v in c.get("saved_not", {}).items() if str((st["saved"] or {}).get(k)).lower() == str(v).lower()]
    if "ended" in c and st["ended"] != c["ended"]:
        f.append(f"ended {st['ended']}, expected {c['ended']}")
    staged = set(st["pending"]) | set(st["saved"] or {})
    f += [f"staged {k}" for k in c.get("pending_never", []) if k in staged]
    reads = sum(1 for t in s.turns for x in t.tool_calls if x.name == "get_changes" and not x.is_error)
    if "read_backs" in c and reads != c["read_backs"]:
        f.append(f"{reads} read-backs, expected {c['read_backs']}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    f += [f"never said {w!r}" for w in c.get("says_all", []) if w.lower() not in spoken]
    f += [f"said {w!r}" for w in c.get("says_never", []) if w.lower() in spoken]
    f += [f"reply over {MAX_WORDS} words" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = DebriefCall()
        for t in scn["turns"]:
            if s.ended:
                break
            take_turn(brain, s, t)
        fails = grade(scn["checks"], s)
        counts = field_counts(scn["checks"], s)
        rows.append({"fields": counts, "id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails, "saved": s.st["saved"],
                     "transcript": [{"rep": t.user, "agent": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    cats: dict[str, list[int]] = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    fields = {k: sum(r["fields"][k] for r in rows) for k in ("right", "wrong", "missed")}
    return {"suite": suite, "mode": brain.name, "passed": sum(r["passed"] for r in rows), "total": len(rows), "fields": fields,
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
            print(f"{r['category']:12} {r['id']:36} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        k = rep["fields"]
        print(f"{rep['mode']} {'scripted' if suite == 'scripted' else 'fresh held-out ' + suite}: {rep['passed']}/{rep['total']} passed · "
              f"fields right {k['right']}, wrong {k['wrong']}, missed {k['missed']}")
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted" and rep["passed"] < rep["total"]:
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
