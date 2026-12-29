"""Score the made-up-policy check in shared/guard.py on its practice and fresh cases.

    python tools/run_policy_check.py            # both sets
    python tools/run_policy_check.py --fresh    # the fresh set only (pushed before the check was written)
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

VOICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VOICE / "shared"))
import guard  # noqa: E402


def score(path: Path) -> tuple[int, int, list[str]]:
    cases = yaml.safe_load(path.read_text())
    ok, notes = 0, []
    for c in cases:
        grounding = (c.get("policy") or "") + "\n" + "\n".join(str(t) for t in c.get("tools", []))
        terms = guard.invented_terms(c["reply"], grounding)
        flagged = bool(terms)
        good = flagged == c["invented"]
        ok += good
        notes.append(f"{'PASS' if good else 'FAIL'}  {c['id']:32} expected {'flag' if c['invented'] else 'pass'}, got {terms or 'pass'}")
    return ok, len(cases), notes


def main() -> int:
    sets = ["policy_claims_fresh.yaml"] if "--fresh" in sys.argv else ["policy_claims_practice.yaml", "policy_claims_fresh.yaml"]
    for name in sets:
        ok, n, notes = score(VOICE / "shared" / "evals" / name)
        print(f"\n[{name}]")
        print("\n".join(notes))
        print(f"{ok}/{n} correct")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
