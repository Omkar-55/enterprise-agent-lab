#!/usr/bin/env python3
"""Data quality checks against a data contract, before a dataset is published.

  check   - runs the contract's checks on a CSV: primary key unique and
            present, required columns, types, allowed values (exact match, so
            stray spaces fail), ranges, patterns, references to another file,
            freshness of the newest timestamp and row count vs the previous
            run. Each failure lists how many rows and the first row numbers.
            Decision: publish, publish_with_warnings or block.
  profile - drafts a contract from a sample file (types, nulls, uniqueness,
            ranges, small value sets) for a person to review.

Standard library only.

Usage:
  dq.py check data.csv --contract contract.json [--previous previous_run.json]
        [--as-of 2026-12-29T09:00:00+05:30] [--format json|md]
  dq.py profile data.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

SAMPLE = 5


def read(path, notes=None):
    """Rows as dicts. Header names are trimmed and, where written another way (LOAN_ID, Loan Id), read as
    snake_case; rows that are only commas are dropped. Each such change is written to `notes`, so the report says
    what was read differently from the file, rather than failing every check or hiding the change."""
    notes = [] if notes is None else notes
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = list(csv.reader(f))
    if not r:
        return []
    header = []
    for h in r[0]:
        h2 = h.strip()
        if h2 and h2 != messy.snake(h2):
            notes.append(f"header {h2!r} read as {messy.snake(h2)!r}")
            h2 = messy.snake(h2)
        header.append(h2)
    rows, blank = [], 0
    for cells in r[1:]:
        if not any(c.strip() for c in cells):
            blank += 1
            continue
        rows.append({h: (cells[i] if i < len(cells) else "") for i, h in enumerate(header)})
    if blank:
        notes.append(f"{blank} empty row(s) dropped")
    return rows


def is_type(v, t):
    try:
        if t == "integer":
            return re.fullmatch(r"-?[0-9]+(\.0+)?", v.strip()) is not None
        if t == "number":
            float(v)
            return True
        if t == "datetime":
            datetime.fromisoformat(v.replace("Z", "+00:00"))
            return True
        if t == "date":
            datetime.strptime(v, "%Y-%m-%d")
            return True
        return True
    except ValueError:
        return False


def check(rows, contract, base_dir, previous=None, as_of=None):
    results = []

    def add(name, column, rows_failed, detail, severity="blocking"):
        results.append({"check": name, "column": column, "passed": not rows_failed, "failed_rows": len(rows_failed),
                        "sample_rows": [r + 2 for r in rows_failed[:SAMPLE]], "detail": detail, "severity": severity})

    pk = contract.get("primary_key", [])
    if pk:
        seen, dups, missing = {}, [], []
        for i, r in enumerate(rows):
            key = tuple(r.get(c, "").strip() for c in pk)
            if any(not k for k in key):
                missing.append(i)
            elif key in seen:
                dups.append(i)
            else:
                seen[key] = i
        add("primary_key_unique", ",".join(pk), dups, f"{len(dups)} duplicate key(s)")
        add("primary_key_present", ",".join(pk), missing, f"{len(missing)} row(s) with an empty key")

    for col, spec in contract.get("columns", {}).items():
        sev = spec.get("severity", "blocking")
        if rows and col not in rows[0]:
            add("column_exists", col, [0], "column missing from the file")
            continue
        vals = [(i, (r.get(col) or "")) for i, r in enumerate(rows)]
        if spec.get("required"):
            bad = [i for i, v in vals if v.strip() == ""]
            add("required", col, bad, f"{len(bad)} empty value(s)", sev)
        present = [(i, v) for i, v in vals if v.strip() != ""]
        t = spec.get("type")
        if t:
            bad = [i for i, v in present if not is_type(v.strip(), t)]
            add("type", col, bad, f"{len(bad)} value(s) not {t}", sev)
        if "allowed" in spec:
            if t in ("integer", "number"):
                allowed_nums = {float(a) for a in spec["allowed"]}
                bad = [i for i, v in present if not is_type(v.strip(), "number") or float(v) not in allowed_nums]
            else:  # exact match on purpose: 'DISBURSED ' with a trailing space is a different value downstream
                allowed = {str(a) for a in spec["allowed"]}
                bad = [i for i, v in present if v not in allowed]
            shown = sorted({repr(rows[i][col]) for i in bad})[:5]
            add("allowed_values", col, bad, f"values not allowed: {', '.join(shown)}" if bad else "all values allowed", sev)
        if "min" in spec or "max" in spec:
            bad = []
            for i, v in present:
                try:
                    x = float(v)
                except ValueError:
                    continue
                if ("min" in spec and x < spec["min"]) or ("max" in spec and x > spec["max"]):
                    bad.append(i)
            add("range", col, bad, f"{len(bad)} value(s) outside [{spec.get('min', '-inf')}, {spec.get('max', 'inf')}]", sev)
        if "pattern" in spec:
            rx = re.compile(spec["pattern"])
            bad = [i for i, v in present if not rx.fullmatch(v)]
            add("pattern", col, bad, f"{len(bad)} value(s) not matching {spec['pattern']}", sev)
        if "references" in spec:
            ref = spec["references"]
            keys = {r[ref["column"]] for r in read(Path(base_dir) / ref["file"])}
            bad = [i for i, v in present if v not in keys]
            add("references", col, bad, f"{len(bad)} value(s) not found in {ref['file']}.{ref['column']}", sev)

    fr = contract.get("freshness")
    if fr and as_of and rows:
        stamps = []
        for r in rows:
            try:
                stamps.append(datetime.fromisoformat(r[fr["column"]].replace("Z", "+00:00")))
            except (ValueError, KeyError):
                pass
        newest = max(stamps) if stamps else None
        age = (as_of - newest).total_seconds() / 3600 if newest else None
        ok = age is not None and age <= fr["max_age_hours"]
        results.append({"check": "freshness", "column": fr["column"], "passed": ok, "failed_rows": 0, "sample_rows": [],
                        "detail": f"newest {newest.isoformat() if newest else 'n/a'} is {age:.1f} h old (limit {fr['max_age_hours']} h)" if newest else "no valid timestamps",
                        "severity": "blocking"})
    rc = contract.get("row_count")
    if rc:
        n = len(rows)
        ok = n >= rc.get("min", 0)
        detail = f"{n} rows (min {rc.get('min', 0)})"
        if previous and rc.get("max_change_vs_previous_pct") is not None and previous.get("row_count"):
            change = (n - previous["row_count"]) / previous["row_count"] * 100
            detail += f"; {change:+.1f}% vs previous run ({previous['row_count']})"
            ok = ok and abs(change) <= rc["max_change_vs_previous_pct"]
        results.append({"check": "row_count", "column": "", "passed": ok, "failed_rows": 0, "sample_rows": [], "detail": detail, "severity": "blocking"})

    failed = [r for r in results if not r["passed"]]
    blocking = [r for r in failed if r["severity"] == "blocking"]
    decision = "block" if blocking else ("publish_with_warnings" if failed else "publish")
    return {"dataset": contract.get("dataset"), "rows": len(rows), "decision": decision,
            "checks_run": len(results), "failed": failed, "passed": [r["check"] + ":" + r["column"] for r in results if r["passed"]]}


def profile(rows):
    cols = {}
    for c in rows[0].keys() if rows else []:
        vals = [r[c] for r in rows]
        present = [v for v in vals if v.strip()]
        t = "string"
        for cand in ("integer", "number", "datetime", "date"):
            if present and all(is_type(v, cand) for v in present):
                t = cand
                break
        spec = {"type": t, "required": len(present) == len(vals)}
        uniq = set(present)
        if t in ("integer", "number") and present:
            nums = [float(v) for v in present]
            spec["observed_min"], spec["observed_max"] = min(nums), max(nums)
        if t == "string" and 0 < len(uniq) <= 10:
            spec["allowed"] = sorted(uniq)
        if len(uniq) == len(vals):
            spec["unique_in_sample"] = True
        spec["null_pct"] = round(100 * (1 - len(present) / len(vals)), 1) if vals else 0
        cols[c] = spec
    return {"dataset": "<name>", "primary_key": [c for c, s in cols.items() if s.get("unique_in_sample")][:1],
            "columns": cols, "_note": "Draft only: observed ranges are from one sample; replace them with business limits."}


def to_markdown(res):
    L = [f"# Data quality: {res['dataset']} - {res['decision'].replace('_', ' ').upper()}", "",
         f"{res['rows']} rows, {res['checks_run']} checks, {len(res['failed'])} failed.", ""]
    if res["failed"]:
        L += ["| Check | Column | Severity | Rows | Example rows | Detail |", "|---|---|---|---|---|---|"]
        L += [f"| {f['check']} | {f['column']} | {f['severity']} | {f['failed_rows'] or ''} | {', '.join(map(str, f['sample_rows']))} | {f['detail']} |" for f in res["failed"]]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("data", type=Path)
    c.add_argument("--contract", type=Path, required=True)
    c.add_argument("--previous", type=Path)
    c.add_argument("--as-of")
    c.add_argument("--format", choices=["json", "md"], default="json")
    pr = sub.add_parser("profile")
    pr.add_argument("data", type=Path)
    a = p.parse_args(argv)
    try:
        notes = []
        rows = read(a.data, notes)
        if a.cmd == "profile":
            print(json.dumps(profile(rows), indent=2))
            return 0
        contract = json.loads(a.contract.read_text())
        prev = json.loads(a.previous.read_text()) if a.previous else None
        as_of = datetime.fromisoformat(a.as_of) if a.as_of else None
        res = check(rows, contract, a.contract.parent, prev, as_of)
        if notes:
            res["read_notes"] = notes
    except (FileNotFoundError, KeyError, ValueError, re.error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0 if res["decision"] != "block" else 1


if __name__ == "__main__":
    sys.exit(main())
