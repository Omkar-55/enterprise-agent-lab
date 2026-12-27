#!/usr/bin/env python3
"""Run every skill script on its bundled examples and compare with golden output.

Usage (from agent_skills/):
  python3 harness/run_examples.py            # run and compare, print a summary
  python3 harness/run_examples.py --show ID  # print one example's output
  python3 harness/run_examples.py --update-golden   # rewrite tests/golden/*.json
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
GOLDEN = ROOT / "tests" / "golden"


def load_cases():
    return json.loads((ROOT / "harness" / "examples.json").read_text())


def run_case(case):
    cwd = SKILLS / case["skill"]
    r = subprocess.run([sys.executable, *case["args"]], cwd=cwd, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--update-golden", action="store_true")
    p.add_argument("--show")
    a = p.parse_args()
    GOLDEN.mkdir(parents=True, exist_ok=True)
    failures = 0
    for case in load_cases():
        if a.show and case["id"] != a.show:
            continue
        code, out, err = run_case(case)
        if a.show:
            print(out or err)
            return 0
        problems = []
        if code != case["exit"]:
            problems.append(f"exit {code}, expected {case['exit']}: {err.strip()[:200]}")
        try:
            got = json.loads(out)
        except json.JSONDecodeError:
            problems.append("output is not JSON")
            got = None
        gpath = GOLDEN / f"{case['id']}.json"
        if got is not None:
            if a.update_golden:
                gpath.write_text(json.dumps(got, indent=2) + "\n")
            elif not gpath.exists():
                problems.append(f"no golden file {gpath.name}; run with --update-golden")
            elif json.loads(gpath.read_text()) != got:
                problems.append("output differs from golden")
        print(f"{'FAIL' if problems else 'ok  '} {case['id']:<16} ({case['skill']})")
        for pr in problems:
            print(f"     - {pr}")
        failures += bool(problems)
    print(f"\n{'updated goldens' if a.update_golden else 'compared with goldens'}: {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
