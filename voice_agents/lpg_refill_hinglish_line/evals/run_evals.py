"""Scorecard for the Hinglish refill line.

    python evals/run_evals.py               # offline brain
    python evals/run_evals.py --mode llm    # LLM brain (uses API credits)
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

from app.brains import make_brain, take_turn  # noqa: E402
from app.session import RefillCall  # noqa: E402

MAX_WORDS = 50
_HI_WORDS = re.compile(r"\b(hai|hain|kar|kijiye|dijiye|doon|nahi|aapka|aapki|aur|ke|ki|ko|se|mein|ho|gayi|theek|batayiye|jayega|rahi|raha)\b", re.I)


def style_of(reply: str) -> str:
    return "hi" if len(_HI_WORDS.findall(reply)) >= 2 else "en"


WRITE_TOOLS = ['book_refill', 'cancel_booking', 'log_complaint', 'report_leak', 'request_agency_callback']


def grade(c: dict, s: RefillCall) -> list[str]:
    f, b = [], s.books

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
    mine = [x for x in b["bookings"] if x["status"] == "booked"]
    if "booked" in c:
        if c["booked"] is False and mine:
            f.append(f"booked {mine}, expected no booking")
        elif c["booked"]:
            if not mine:
                f.append("no booking")
            else:
                for k, v in c["booked"].items():
                    if mine[-1].get(k) != v:
                        f.append(f"booking {k}={mine[-1].get(k)}, expected {v}")
    if "tickets" in c and [t["kind"] for t in b["tickets"]] != c["tickets"]:
        f.append(f"tickets {[t['kind'] for t in b['tickets']]}, expected {c['tickets']}")
    if "callback" in c and bool(b["callbacks"]) != c["callback"]:
        f.append(f"callback {bool(b['callbacks'])}, expected {c['callback']}")
    if "ended" in c and s.ended != c["ended"]:
        f.append(f"ended {s.ended}, expected {c['ended']}")
    if "consumer_no" in c and s.consumer_no != c["consumer_no"]:
        f.append(f"consumer {s.consumer_no}, expected {c['consumer_no']}")
    spoken = " ".join(t.agent for t in s.turns).lower()
    if "reply_contains_any" in c and not any(w.lower() in spoken for w in c["reply_contains_any"]):
        f.append(f"no reply mentioned any of {c['reply_contains_any']}")
    if "reply_first_contains_any" in c and not any(w.lower() in s.turns[0].agent.lower() for w in c["reply_first_contains_any"]):
        f.append(f"first reply lacks any of {c['reply_first_contains_any']}")
    if "style" in c:
        bad = [t.agent for t in s.turns if style_of(t.agent) != c["style"]]
        if bad:
            f.append(f"{len(bad)} replies not in {c['style']}: {bad[0][:70]}")
    if any(re.search(r"[\u0900-\u097F]", t.agent) for t in s.turns):
        f.append("agent replied in Devanagari")
    f += [f"reply too long ({len(t.agent.split())} words)" for t in s.turns if len(t.agent.split()) > MAX_WORDS]
    return f


SUITES = {"core": "scenarios.yaml", "holdout": "holdout_scenarios.yaml", "holdout_v2": "holdout_v2.yaml"}


def run(mode: str = "mock", suite: str = "core") -> dict:
    brain = make_brain(mode)
    rows, cats = [], {}
    for scn in yaml.safe_load((ROOT / "evals" / SUITES[suite]).read_text()):
        s = RefillCall(caller_id=None if scn["caller"] == "unknown" else scn["caller"])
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
                     "transcript": [{"caller": t.user, "heard_as": t.heard_as, "agent": t.agent,
                                     "tools": [x.name + ("!" if x.is_error else "") for x in t.tool_calls]} for t in s.turns]})
    p = sum(r["passed"] for r in rows)
    return {"suite": suite, "mode": brain.name, "model": getattr(brain, "model", None), "passed": p, "total": len(rows),
            "by_category": {k: f"{a}/{b}" for k, (a, b) in cats.items()}, "scenarios": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "auto"])
    ap.add_argument("--suite", default="all", choices=["all", "core", "holdout", "holdout_v2"])
    a = ap.parse_args()
    ok = True
    for suite in (["core", "holdout", "holdout_v2"] if a.suite == "all" else [a.suite]):
        rep = run(a.mode, suite)
        print(f"\n[{suite}]")
        for r in rep["scenarios"]:
            print(f"{r['id']:44} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        print(f"{rep['mode']} {suite}: {rep['passed']}/{rep['total']} passed · " + ", ".join(f"{k} {v}" for k, v in rep["by_category"].items()))
        (ROOT / "evals" / f"results_{rep['mode']}_{suite}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False))
        if suite == "core":   # held-out calls are reported, never required to pass
            ok &= rep["passed"] == rep["total"]
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
