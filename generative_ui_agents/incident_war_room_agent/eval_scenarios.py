"""Scenario eval for alert grouping and the suspect service.

    python eval_scenarios.py

Each scenario in eval/scenarios.json is an alert stream (service, minute,
signal), the deploys before it, and the groups and suspects an experienced
on-call engineer would pick. A scenario passes when every group has exactly
the expected services and the expected suspect. No model is involved.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from incidents import correlate  # noqa: E402


def load(name: str = "scenarios.json") -> list[dict]:
    return json.loads((HERE / "eval" / name).read_text())


def check(sc: dict) -> tuple[bool, str]:
    alerts = [{"id": f"{sc['id']}-{i}", "service": s, "minute": m, "signal": sig, "text": "", "state": "firing"}
              for i, (s, m, sig) in enumerate(sc["alerts"])]
    deploys = [{"service": s, "minute": m, "version": "vX", "previous": "vW", "change": "change"}
               for s, m in sc["deploys"]]
    got = sorted(({"services": c.services, "suspect": c.suspect} for c in correlate(alerts, deploys=deploys)),
                 key=lambda g: g["services"])
    want = sorted(sc["expect"], key=lambda g: g["services"])
    if got == want:
        return True, ""
    return False, f"got {got}, expected {want}"


def main() -> None:
    # scenarios.json is the development set the grouping rules were tuned on; heldout.json was written
    # after the last change to the rules and never used to tune them.
    for name in ("scenarios.json", "heldout.json"):
        scenarios = load(name)
        results = [(sc, *check(sc)) for sc in scenarios]
        passed = sum(ok for _, ok, _ in results)
        print(f"{name}: {passed} of {len(scenarios)} scenarios pass ({passed / len(scenarios):.0%})")
        for sc, ok, why in results:
            print(f"  {'pass' if ok else 'FAIL'} {sc['id']} {sc['name']}" + (f": {why}" if why else ""))


if __name__ == "__main__":
    main()
