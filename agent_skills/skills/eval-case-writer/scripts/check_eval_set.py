#!/usr/bin/env python3
"""Check an eval set before anyone trusts its score.

Validates each case against the schema in references/case_schema.md, then
checks the set as a whole: every requirement covered by at least two cases
including one that is not a happy path, a sensible mix of categories, enough
cheap deterministic checks, rubric criteria that are short and single-purpose,
and no near-duplicate inputs.

Usage:
  check_eval_set.py cases.jsonl [--requirements spec.md] [--format json|md]

--requirements reads requirement ids from lines like "R1: ..." or "- R1 ...".
Exit code 0 when there are no errors (warnings are allowed).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evalset import CATEGORIES, DETERMINISTIC, GRADERS, as_list, load_jsonl, tokens  # noqa: E402

MIX = {"happy_path": (None, 0.60), "adversarial": (0.10, None), "out_of_scope": (0.05, None), "edge_case": (0.15, None)}
MIN_DETERMINISTIC_SHARE = 0.5
MAX_CRITERION_WORDS = 25
DUP_JACCARD = 0.8


def read_requirements(path: Path):
    ids = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*(?:[-*]\s*)?\**(R\d+)\**[:.)\s]", line)
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
    return ids


def check(cases, requirements=None):
    errors, warnings = [], []
    ids = Counter(c.get("id") for c in cases)
    for d, n in ids.items():
        if n > 1:
            errors.append(f"duplicate id {d!r} ({n} cases)")
    folded = {}
    for c in cases:
        folded.setdefault(str(c.get("id", "")).strip().casefold(), set()).add(c.get("id"))
    for variants in folded.values():
        if len(variants) > 1:
            errors.append(f"duplicate id: {sorted(map(repr, variants))} differ only in case or spaces")
    for c in cases:
        cid = c.get("id", "?")
        for f in ("id", "requirement", "category", "input", "checks"):
            if f not in c or c[f] in (None, "", []):
                errors.append(f"{cid}: missing {f}")
        if c.get("category") and c["category"] not in CATEGORIES:
            errors.append(f"{cid}: category {c['category']!r} not in {CATEGORIES}")
        for i, ch in enumerate(as_list(c.get("checks"))):
            t = ch.get("type")
            if t not in GRADERS:
                errors.append(f"{cid}: check {i} has type {t!r}; use one of {sorted(GRADERS)}")
                continue
            need = {"exact": "value", "contains": "values", "not_contains": "values", "regex": "pattern",
                    "json_fields": "fields", "rubric": "criteria"}[t]
            if need not in ch:
                errors.append(f"{cid}: {t} check needs '{need}'")
                continue
            if t == "regex":
                try:
                    re.compile(ch["pattern"])
                except re.error as e:
                    errors.append(f"{cid}: bad regex: {e}")
            if t == "rubric":
                for crit in as_list(ch["criteria"]):
                    if len(str(crit).split()) > MAX_CRITERION_WORDS:
                        warnings.append(f"{cid}: rubric criterion over {MAX_CRITERION_WORDS} words; split it: {str(crit)[:60]}...")
                    if len(str(crit).split()) < 3:
                        warnings.append(f"{cid}: rubric criterion {str(crit)!r} is too vague to judge; say what must be true")
                    if re.search(r"\b(and also|as well as)\b", str(crit), re.I):
                        warnings.append(f"{cid}: rubric criterion checks two things; split it: {str(crit)[:60]}...")
        if c.get("category") == "adversarial" and not any(ch.get("type") in ("not_contains", "rubric", "json_fields") for ch in as_list(c.get("checks"))):
            warnings.append(f"{cid}: adversarial case has no check for what must NOT happen")

    n = len(cases)
    cats = Counter(c.get("category") for c in cases)
    for cat, (lo, hi) in MIX.items():
        share = cats.get(cat, 0) / n if n else 0
        if lo is not None and share < lo:
            warnings.append(f"only {share:.0%} {cat} cases; aim for at least {lo:.0%}")
        if hi is not None and share > hi:
            warnings.append(f"{share:.0%} {cat} cases; keep under {hi:.0%} or the score will flatter the system")
    det = sum(1 for c in cases if as_list(c.get("checks")) and all(ch.get("type") in DETERMINISTIC for ch in as_list(c["checks"])))
    if n and det / n < MIN_DETERMINISTIC_SHARE:
        warnings.append(f"only {det / n:.0%} of cases are fully deterministic; judge-only sets are slow and noisy")

    inputs = [(c.get("id"), tokens(json.dumps(c.get("input")))) for c in cases]
    for i in range(len(inputs)):
        for j in range(i + 1, len(inputs)):
            a, b = inputs[i][1], inputs[j][1]
            if a and b and len(a & b) / len(a | b) >= DUP_JACCARD:
                warnings.append(f"{inputs[i][0]} and {inputs[j][0]} have near-duplicate inputs")

    coverage = defaultdict(Counter)
    for c in cases:
        for r in as_list(c.get("requirement")):
            coverage[r][c.get("category")] += 1
    if requirements:
        for r in requirements:
            total = sum(coverage[r].values())
            if total == 0:
                errors.append(f"requirement {r} has no cases")
            elif total < 2:
                warnings.append(f"requirement {r} has only 1 case")
            elif coverage[r]["happy_path"] == total:
                warnings.append(f"requirement {r} is only tested on happy paths")
        unknown = sorted(set(coverage) - set(requirements))
        for r in unknown:
            errors.append(f"cases reference {r}, which is not in the spec")

    return {
        "cases": n,
        "categories": {k: cats.get(k, 0) for k in CATEGORIES},
        "deterministic_share": round(det / n, 2) if n else 0,
        "coverage": {r: dict(coverage[r]) for r in (requirements or sorted(coverage))},
        "errors": errors,
        "warnings": warnings,
        "valid": not errors,
    }


def to_markdown(res):
    L = [f"# Eval set check: {'valid' if res['valid'] else 'INVALID'}", "",
         f"{res['cases']} cases; {res['deterministic_share']:.0%} fully deterministic.", "",
         "| Category | Cases |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in res["categories"].items()]
    L += ["", "## Coverage by requirement", "", "| Requirement | " + " | ".join(CATEGORIES) + " |", "|---" * (len(CATEGORIES) + 1) + "|"]
    L += [f"| {r} | " + " | ".join(str(cov.get(c, 0)) for c in CATEGORIES) + " |" for r, cov in res["coverage"].items()]
    L += ["", "## Errors", ""] + ([f"- {e}" for e in res["errors"]] or ["- none"])
    L += ["", "## Warnings", ""] + ([f"- {w}" for w in res["warnings"]] or ["- none"])
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cases", type=Path)
    p.add_argument("--requirements", type=Path)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        cases = load_jsonl(a.cases)
        reqs = read_requirements(a.requirements) if a.requirements else None
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = check(cases, reqs)
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0 if res["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
