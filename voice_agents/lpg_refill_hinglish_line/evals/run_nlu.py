"""Accuracy of the Hinglish normaliser on single utterances: intent, yes/no, digits, day, part of day, reply style.

    python evals/run_nlu.py
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.hinglish import hear  # noqa: E402

TODAY = date(2026, 12, 29)   # a Tuesday, as in gas.yaml


def check(case: dict) -> list[str]:
    h, f = hear(case["say"], TODAY), []
    main = h.intents[0] if h.intents else "none"
    if case.get("intent") is not None and main != case["intent"]:
        f.append(f"intent {main}, expected {case['intent']}")
    for k in ("yes", "no"):
        if k in case and getattr(h, k) != case[k]:
            f.append(f"{k} {getattr(h, k)}")
    if "digits" in case and h.digits != case["digits"]:
        f.append(f"digits {h.digits}, expected {case['digits']}")
    if "day" in case and h.day != TODAY + timedelta(days=case["day"]):
        f.append(f"day {h.day}, expected +{case['day']}")
    if "part" in case and h.part != case["part"]:
        f.append(f"part {h.part}, expected {case['part']}")
    if "style" in case and h.style != case["style"]:
        f.append(f"style {h.style}, expected {case['style']}")
    return f


def score(name: str) -> dict:
    cases = yaml.safe_load((ROOT / "evals" / f"nlu_{name}.yaml").read_text())
    rows = [{"say": c["say"], "heard_as": hear(c["say"], TODAY).text, "failures": check(c)} for c in cases]
    ok = sum(not r["failures"] for r in rows)
    return {"set": name, "passed": ok, "total": len(rows), "misses": [r for r in rows if r["failures"]]}


def main() -> None:
    out = [score("dev"), score("holdout")]
    for r in out:
        print(f"{r['set']:8} {r['passed']}/{r['total']}")
        for m in r["misses"]:
            print(f"   miss: \"{m['say']}\" (heard as \"{m['heard_as']}\"): {'; '.join(m['failures'])}")
    (ROOT / "evals" / "results_nlu.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    sys.exit(0 if out[0]["passed"] == out[0]["total"] else 1)   # the dev set must pass; held-out is reported


if __name__ == "__main__":
    main()
