#!/usr/bin/env python3
"""Held-out messy inputs for the featured skills.

Each featured skill has a heldout/ folder with inputs written to look like real
exports (renamed headers, symbols in amounts, Excel artefacts, re-keyed
duplicates, broken rows) and a cases.json that says what a correct result is.
Each round is pushed before any fix that uses it (git shows that order; it does
not show whether the expected results were written before a script first ran on
the files), and the scripts are not changed to pass a round that measures them: a case that fails stays failed and
is reported. This is the honest number for "does it cope with data it has not
seen", next to the golden tests the scripts were built against.

A check is [path, op, value]:
  path   dotted keys into the JSON output; [n] picks an index; [field=value]
         picks the first list item whose field equals value; "$stderr" is the
         error text, "$stdout" the output text, "$output" both; "$exit" is the exit code
  op     eq | ne | contains | not_contains | gte | lte | exists | absent
         contains on a list of dicts with "code" checks the codes

Usage:
  heldout_eval.py [--skill NAME] [--write]   # --write updates each skill's heldout/RESULTS.md
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
MISSING = object()


def walk(obj, path):
    for part in re.findall(r"[^.\[\]]+|\[[^\]]*\]", path):
        if part.startswith("["):
            inner = part[1:-1]
            if "=" in inner:
                k, v = inner.split("=", 1)
                obj = next((x for x in obj if isinstance(x, dict) and str(x.get(k)) == v), MISSING) if isinstance(obj, list) else MISSING
            else:
                try:
                    obj = obj[int(inner)]
                except (IndexError, ValueError, TypeError, KeyError):
                    obj = MISSING
        else:
            obj = obj.get(part, MISSING) if isinstance(obj, dict) else MISSING
        if obj is MISSING:
            return MISSING
    return obj


def check(value, op, want):
    if op == "exists":
        return value is not MISSING
    if op == "absent":
        return value is MISSING
    if op == "ne":
        return value is MISSING or value != want
    if value is MISSING:
        return False
    if op == "eq":
        return value == want or (isinstance(value, (int, float)) and isinstance(want, (int, float)) and abs(value - want) < 1e-6)
    if op == "ne":
        return value is MISSING or value != want
    if op in ("contains", "not_contains"):
        if isinstance(value, list):
            items = [x.get("code") if isinstance(x, dict) and "code" in x else (json.dumps(x) if isinstance(x, dict) else x) for x in value]
            hit = want in items or any(isinstance(x, str) and want in x for x in items)
        else:
            hit = str(want).lower() in str(value).lower()
        return hit if op == "contains" else not hit
    if op == "gte":
        return value >= want
    if op == "lte":
        return value <= want
    raise ValueError(f"unknown op {op}")


def run_case(skill_dir, case):
    p = subprocess.run([sys.executable, *case["args"]], cwd=skill_dir, capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(p.stdout) if p.stdout.strip() else {}
    except json.JSONDecodeError:
        out = {}
    crashed = "Traceback" in p.stderr
    results = []
    for path, op, *want in case["checks"]:
        if path == "$exit":
            v = p.returncode
        elif path == "$stderr":
            v = p.stderr
        elif path == "$stdout":
            v = p.stdout
        elif path == "$output":
            v = p.stdout + p.stderr
        else:
            v = walk(out, path)
        ok = check(v, op, want[0] if want else None)
        results.append({"check": f"{path} {op} {json.dumps(want[0]) if want else ''}".strip(), "ok": ok,
                        "got": None if v is MISSING else (v if not isinstance(v, str) or len(v) < 160 else v[:160] + "...")})
    passed = all(r["ok"] for r in results) and not crashed
    return {"id": case["id"], "what": case["what"], "passed": passed, "crashed": crashed, "exit": p.returncode,
            "checks": results}


def rounds(name):
    d = SKILLS / name / "heldout"
    out = [("round1", d / "cases.json")] if (d / "cases.json").exists() else []
    out += sorted((p.parent.name, p) for p in d.glob("round*/cases.json"))
    return out


def skill_results(name, rnd=None):
    """Results for one round (default: the latest)."""
    rs = dict(rounds(name))
    key = rnd or list(rs)[-1]
    spec = json.loads(rs[key].read_text())
    return spec, [run_case(SKILLS / name, c) for c in spec["cases"]]


def to_md(name, by_round):
    L = [f"# Held-out messy inputs: {name}", "",
         "Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the",
         "expected results were written before the script first ran on the files; for many rounds the two arrived together. A round",
         "is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest",
         "number. Regenerate with `python3 harness/heldout_eval.py --skill " + name + " --write`.", ""]
    for rnd, (spec, res) in by_round.items():
        n, ok = len(res), sum(r["passed"] for r in res)
        L += [f"## {rnd.replace('round', 'Round ')}: {ok} of {n} pass", "", spec["about"], ""]
        if spec.get("first_run"):
            L += [f"First run, before any fix: {spec['first_run']}.", ""]
        L += ["| Case | What is messy about it | Result |", "|---|---|---|"]
        for r in res:
            if r["passed"]:
                verdict = "pass"
            else:
                bad = [c for c in r["checks"] if not c["ok"]]
                verdict = "crash" if r["crashed"] else "fail: " + "; ".join(f"`{c['check']}` got `{json.dumps(c['got'])[:200]}`" for c in bad[:2])
            L.append(f"| {r['id']} | {r['what']} | {verdict} |")
        if spec.get("notes"):
            L += ["", spec["notes"]]
        L.append("")
    return "\n".join(L)


def featured():
    return sorted(p.parent.parent.name for p in SKILLS.glob("*/heldout/cases.json"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    names = [a.skill] if a.skill else featured()
    summary = {}
    totals = {}
    for name in names:
        by_round = {rnd: skill_results(name, rnd) for rnd, _ in rounds(name)}
        summary[name] = {}
        for rnd, (spec, res) in by_round.items():
            k = sum(r["passed"] for r in res)
            summary[name][rnd] = {"passed": k, "cases": len(res), "failed": [r["id"] for r in res if not r["passed"]]}
            t = totals.setdefault(rnd, [0, 0]); t[0] += k; t[1] += len(res)
        if a.write:
            (SKILLS / name / "heldout" / "RESULTS.md").write_text(to_md(name, by_round))
            (SKILLS / name / "heldout" / "results.json").write_text(json.dumps({r: res for r, (_, res) in by_round.items()}, indent=2) + "\n")
    print(json.dumps({"totals": {r: {"passed": t[0], "cases": t[1]} for r, t in totals.items()}, "skills": summary}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
