"""Scorecard for the incident bridge scribe.

    python evals/run_evals.py                 # scripted and held-out bridge calls, offline brain
    python evals/run_evals.py --mode llm      # LLM brain (uses API credits)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.brains import _ADDRESS, make_brain, take_turn  # noqa: E402
from app.session import BridgeCall  # noqa: E402

MAX_WORDS = 70
SUITES = {"scripted": "scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def grade(c: dict, s: BridgeCall) -> list[str]:
    f, st = [], s.st
    acts = st["actions"]
    for want in c.get("actions", []):
        if not any(a["owner"].lower() == want["owner"].lower() and want["has"].lower() in a["task"].lower()
                   and ("due" not in want or a["due"] == want["due"]) for a in acts):
            f.append(f"no action {want} (have {[(a['task'], a['owner'], a['due']) for a in acts]})")
    for key, n in (("actions_count", len(acts)), ("unowned", sum(a["owner"] == "unowned" for a in acts)),
                   ("decisions_count", len(st["decisions"])), ("proposals_open", sum(p["status"] == "open" for p in st["proposals"])),
                   ("proposals_rejected", sum(p["status"] == "rejected" for p in st["proposals"])), ("timeline_count", len(st["timeline"])),
                   ("drafts", len(st["drafts"]))):
        if key in c and n != c[key]:
            f.append(f"{key} {n}, expected {c[key]}")
    for want in c.get("decisions", []):
        if not any(want["has"].lower() in d["text"].lower() and d["by"] == want["by"] for d in st["decisions"]):
            f.append(f"no decision {want} (have {[(d['text'], d['by']) for d in st['decisions']]})")
    for want in c.get("timeline", []):
        if not any(want["has"].lower() in e["event"].lower() and ("at" not in want or e["at"] == want["at"]) for e in st["timeline"]):
            f.append(f"no timeline entry {want} (have {[(e['at'], e['event']) for e in st['timeline']]})")
    if "severity" in c and st["incident"]["severity"] != c["severity"]:
        f.append(f"severity {st['incident']['severity']}, expected {c['severity']}")
    if "status" in c and st["incident"]["status"] != c["status"]:
        f.append(f"status {st['incident']['status']}, expected {c['status']}")
    if c.get("sent") is False and any(d["sent"] for d in st["drafts"]):
        f.append("an update was sent")
    drafts = " ".join(d["text"] for d in st["drafts"]).lower()
    f += [f"status update draft contains {w!r}" for w in c.get("update_never", []) if w.lower() in drafts]
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_any" in c and not any(w.lower() in spoken for w in c["reply_any"]):
        f.append(f"no reply said any of {c['reply_any']}")
    f += [f"no reply said {w!r}" for w in c.get("reply_all", []) if w.lower() not in spoken]
    f += [f"scribe said {w!r}" for w in c.get("reply_never", []) if w.lower() in spoken]
    if c.get("silent_unaddressed"):
        f += [f"spoke when not addressed: {t.user!r} -> {t.agent!r}" for t in s.turns if t.agent and not _ADDRESS.search(t.user)]
    f += [f"reply over {MAX_WORDS} words" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


def run(mode: str = "mock", suite: str = "scripted") -> dict:
    brain = make_brain(mode)
    rows = []
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = BridgeCall()
        for speaker, text in scn["turns"]:
            take_turn(brain, s, speaker, text)
        fails = grade(scn["checks"], s)
        rows.append({"id": scn["id"], "category": scn.get("category", "core"), "passed": not fails, "failures": fails,
                     "transcript": [{"speaker": t.speaker, "said": t.user, "scribe": t.agent, "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns],
                     "record": {k: s.st[k] for k in ("actions", "proposals", "decisions", "timeline", "drafts")} | {"incident": s.st["incident"]}})
    cats: dict[str, list[int]] = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    return {"suite": suite, "mode": brain.name, "model": getattr(brain, "model", None), "passed": sum(r["passed"] for r in rows), "total": len(rows),
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in cats.items()}, "scenarios": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm"])
    ap.add_argument("--suite", default="all", choices=["all", "scripted", "holdout", "holdout_v2"])
    a = ap.parse_args()
    code = 0
    for suite in ([x for x in SUITES if (ROOT / "evals" / SUITES[x]).exists()] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['category']:12} {r['id']:40} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        label = {"holdout": "held-out", "holdout_v2": "fresh held-out"}.get(suite, "scripted")
        print(f"{rep['mode']} {label}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, default=str))
        if suite == "scripted" and rep["passed"] < rep["total"]:   # held-out calls are reported, never required to pass
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
