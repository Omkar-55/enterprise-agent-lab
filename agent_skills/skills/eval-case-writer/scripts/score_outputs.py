#!/usr/bin/env python3
"""Score a system's outputs against an eval set.

Deterministic checks (exact, contains, not_contains, regex, json_fields) are
scored here. Rubric checks are listed for a judge (a model or a person) and,
if a judge file is given, merged in. Reports the pass rate overall, by
category and by requirement, compares it with the launch pass bar, and lists
every failure with the reason.

Usage:
  score_outputs.py cases.jsonl outputs.jsonl [--judgements judge.jsonl]
                   [--pass-bar 0.9] [--format json|md]

outputs.jsonl lines:    {"id": "...", "output": "..."}
judgements.jsonl lines: {"id": "...", "pass": true, "note": "..."}   (one per case with a rubric)
Exit code 0 if the pass bar is met, 1 if not.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evalset import as_list, grade_check, load_jsonl  # noqa: E402


def score(cases, outputs, judgements=None, pass_bar=0.9):
    outs = {o["id"]: o.get("output", "") for o in outputs}
    judged = {j["id"]: j for j in (judgements or [])}
    results = []
    for c in cases:
        cid = c["id"]
        if cid not in outs:
            results.append({"id": cid, "status": "missing_output", "reasons": ["no output for this case"]})
            continue
        reasons, needs_judge = [], False
        for ch in as_list(c["checks"]):
            ok, detail = grade_check(ch, outs[cid])
            if ok is None:
                if cid in judged:
                    if not judged[cid].get("pass"):
                        reasons.append(f"rubric: {judged[cid].get('note', 'judge failed it')}")
                else:
                    needs_judge = True
            elif not ok:
                reasons.append(f"{ch['type']}: {detail}".rstrip(": "))
        status = "fail" if reasons else ("needs_judge" if needs_judge else "pass")
        results.append({"id": cid, "status": status, "reasons": reasons,
                        "category": c.get("category"), "requirement": as_list(c.get("requirement")),
                        "severity": c.get("severity", "normal")})

    scored = [r for r in results if r["status"] in ("pass", "fail")]

    def rate(rows):
        rows = [r for r in rows if r["status"] in ("pass", "fail")]
        return round(sum(r["status"] == "pass" for r in rows) / len(rows), 3) if rows else None

    by_cat, by_req = defaultdict(list), defaultdict(list)
    for r in results:
        by_cat[r.get("category")].append(r)
        for q in r.get("requirement", []):
            by_req[q].append(r)
    overall = rate(scored)
    critical_fails = [r["id"] for r in results if r["status"] == "fail" and r.get("severity") == "critical"]
    return {
        "cases": len(cases),
        "scored": len(scored),
        "needs_judge": [r["id"] for r in results if r["status"] == "needs_judge"],
        "missing_output": [r["id"] for r in results if r["status"] == "missing_output"],
        "pass_rate": overall,
        "pass_bar": pass_bar,
        "critical_failures": critical_fails,
        "meets_bar": bool(overall is not None and overall >= pass_bar and not critical_fails),
        "by_category": {k: rate(v) for k, v in sorted(by_cat.items(), key=lambda x: str(x[0]))},
        "by_requirement": {k: rate(v) for k, v in sorted(by_req.items())},
        "failures": [r for r in results if r["status"] == "fail"],
    }


def to_markdown(res):
    pr = "n/a" if res["pass_rate"] is None else f"{res['pass_rate']:.0%}"
    L = [f"# Eval score: {pr} (bar {res['pass_bar']:.0%}) - {'MEETS BAR' if res['meets_bar'] else 'BELOW BAR'}", "",
         f"Scored {res['scored']} of {res['cases']} cases. Waiting on a judge: {len(res['needs_judge'])}. Missing output: {len(res['missing_output'])}."]
    if res["critical_failures"]:
        L.append(f"Critical cases failed (block launch whatever the rate): {', '.join(res['critical_failures'])}")
    L += ["", "| Category | Pass rate |", "|---|---|"]
    L += [f"| {k} | {'n/a' if v is None else f'{v:.0%}'} |" for k, v in res["by_category"].items()]
    L += ["", "| Requirement | Pass rate |", "|---|---|"]
    L += [f"| {k} | {'n/a' if v is None else f'{v:.0%}'} |" for k, v in res["by_requirement"].items()]
    L += ["", "## Failures", ""]
    L += [f"- **{f['id']}** ({f['category']}, {f['severity']}): {'; '.join(f['reasons'])}" for f in res["failures"]] or ["- none"]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cases", type=Path)
    p.add_argument("outputs", type=Path)
    p.add_argument("--judgements", type=Path)
    p.add_argument("--pass-bar", type=float, default=0.9)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        res = score(load_jsonl(a.cases), load_jsonl(a.outputs),
                    load_jsonl(a.judgements) if a.judgements else None, a.pass_bar)
    except (ValueError, FileNotFoundError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0 if res["meets_bar"] else 1


if __name__ == "__main__":
    sys.exit(main())
