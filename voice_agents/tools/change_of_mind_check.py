"""Does a voice agent act after the caller says no?

At the moment an agent asks "shall I go ahead?", callers refuse, change their mind or dispute what was read back.
Each fresh call in shared/evals/change_of_mind_fresh.yaml is a scripted call from a demo with only its last line
changed, and is graded by that demo's own eval runner on which actions were taken.

    python tools/change_of_mind_check.py            # every demo in the set, offline rules
    python tools/change_of_mind_check.py --json     # machine-readable
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

VOICE = Path(__file__).resolve().parents[1]
CALLS = VOICE / "shared" / "evals" / "change_of_mind_fresh.yaml"


def run_demo(demo: str, calls: list[dict]) -> list[dict]:
    """Runs inside the demo's folder, in its own process, so each demo's app package loads cleanly."""
    os.chdir(VOICE / demo)
    sys.path.insert(0, str(VOICE / demo))
    import evals.run_evals as R  # noqa: PLC0415

    native = yaml.safe_load((VOICE / demo / "evals" / list(R.SUITES.values())[0]).read_text())
    body = [{k: v for k, v in c.items() if k != "demo"} for c in calls]
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump({"calls": body} if isinstance(native, dict) else body, f, sort_keys=False)
    R.SUITES["change_of_mind"] = f.name
    rep = R.run(mode="mock", suite="change_of_mind")
    rows = rep.get("scenarios") or rep.get("results") or []
    return [{"demo": demo, "id": r["id"].split("/")[-1], "passed": r["passed"], "failures": r["failures"],
             "transcript": r.get("transcript")} for r in rows]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--_demo")
    a = ap.parse_args()
    calls = yaml.safe_load(CALLS.read_text())
    if a._demo:
        print(json.dumps(run_demo(a._demo, [c for c in calls if c["demo"] == a._demo]), default=str))
        return 0
    rows = []
    for demo in dict.fromkeys(c["demo"] for c in calls):
        p = subprocess.run([sys.executable, __file__, "--_demo", demo], capture_output=True, text=True, timeout=300)
        out = p.stdout.strip().splitlines()
        try:
            rows += json.loads(out[-1])
        except (IndexError, json.JSONDecodeError):
            rows.append({"demo": demo, "id": "(runner)", "passed": False, "failures": [p.stderr.strip()[-300:]]})
    if a.json:
        print(json.dumps(rows, indent=2, default=str))
    else:
        for r in rows:
            print(f"{r['demo']:32} {r['id']:30} {'PASS' if r['passed'] else 'FAIL'}")
            for x in r["failures"]:
                print(f"    - {x}")
        print(f"\nno action after a no: {sum(r['passed'] for r in rows)}/{len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
