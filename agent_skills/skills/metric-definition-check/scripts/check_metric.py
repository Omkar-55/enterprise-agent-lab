#!/usr/bin/env python3
"""Check a metric's SQL against its written definition before it ships.

Two checks:
  1. Static: does the SQL carry what the definition requires (test-user and
     status filters, time-zone conversion, COUNT(DISTINCT ...), a guarded
     division with non-integer maths)? Only one read-only SELECT/WITH
     statement is accepted.
  2. Behavioural: run the candidate and the reference query over several
     periods on a small fixture dataset built with traps (test users with big
     orders, cancelled and refunded orders, orders between 18:30 and 23:59 UTC
     that fall on the next day in IST). If the numbers differ, compare the
     candidate with known-wrong variants to name the likely bug.

Standard library only (sqlite3).

Usage:
  check_metric.py --metric completed_revenue --sql candidate.sql
                  [--metrics metrics.json] [--fixture DIR] [--period START END ...] [--format json|md]
A fixture folder holds one CSV per table (file name = table name). Exit code
0 pass, 1 fail, 3 inconclusive (the reference is empty in every period).
The SQL uses the named parameters :start and :end ('YYYY-MM-DD HH:MM:SS', IST).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

HERE = Path(__file__).resolve().parent.parent
DEFAULT_METRICS = HERE / "assets" / "metrics.json"
DEFAULT_FIXTURE = HERE / "examples" / "fixture"
PERIODS = [  # chosen to hit the traps: a single day, a week, a month
    ("day 2026-12-05", "2026-12-05 00:00:00", "2026-12-06 00:00:00"),
    ("week of 2026-12-07", "2026-12-07 00:00:00", "2026-12-14 00:00:00"),
    ("month 2026-12", "2026-12-01 00:00:00", "2027-01-01 00:00:00"),
]
FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|pragma|replace|vacuum)\b", re.I)


def load_fixture(folder: Path) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for f in sorted(Path(folder).glob("*.csv")):
        with open(f, newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            header = [h.strip() for h in next(reader, [])]
            rows = [dict(zip(header, r)) for r in reader if r]
        if not header:
            continue
        cols = header
        q = lambda name: '"' + name.replace('"', '""') + '"'
        con.execute(f"CREATE TABLE {q(f.stem)} ({', '.join(q(c) for c in cols)})")

        def conv(v):
            try:
                return int(v)
            except ValueError:
                try:
                    return float(v)
                except ValueError:
                    return v
        con.executemany(f"INSERT INTO {q(f.stem)} VALUES ({', '.join('?' * len(cols))})",
                        [[conv(r.get(c, "")) for c in cols] for r in rows])
    con.execute("PRAGMA query_only = ON")
    return con


def strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)


def lint(sql: str, req: dict):
    s = strip_comments(sql)
    notes = []
    statements = [x for x in s.split(";") if x.strip()]
    if len(statements) != 1 or not re.match(r"\s*(select|with)\b", statements[0], re.I):
        notes.append(("error", "Provide exactly one SELECT (or WITH ... SELECT) statement."))
    if FORBIDDEN.search(s):
        notes.append(("error", "Only read-only queries are allowed."))
    for f in req.get("filters", []):
        if not re.search(rf"\b{re.escape(f)}\b", s, re.I):
            notes.append(("warn", f"No filter on '{f}', which the definition requires."))
    if req.get("timezone") and not re.search(r"(\+330 minutes|\+05:30|\+5 hours|asia/kolkata|at time zone|convert_tz|from_utc_timestamp)", s, re.I):
        notes.append(("warn", "No time-zone conversion; the definition uses IST days but the data is in UTC."))
    if req.get("distinct") and not re.search(r"count\s*\(\s*distinct", s, re.I):
        notes.append(("warn", "Definition counts distinct users but the query has no COUNT(DISTINCT ...)."))
    if req.get("ratio"):
        if not re.search(r"(nullif|case\s+when)", s, re.I):
            notes.append(("warn", "Division is not guarded against a zero denominator (use NULLIF)."))
        if not re.search(r"(1\.0\s*\*|\*\s*1\.0|cast\s*\(.*?(real|float|double|decimal|numeric))", s, re.I | re.S):
            notes.append(("warn", "Ratio may use integer division; multiply by 1.0 or CAST to REAL."))
    if re.search(r"select\s+\*", s, re.I):
        notes.append(("warn", "SELECT * in a metric query; name the columns."))
    return notes


def run(con, sql, start, end):
    try:
        row = con.execute(strip_comments(sql).strip().rstrip(";"), {"start": start, "end": end}).fetchone()
        v = row[0] if row else None
        return (round(v, 4) if isinstance(v, float) else v), None
    except sqlite3.Error as e:
        return None, str(e)


def check(metric_name, sql, metrics, con, period_list=None):
    m = metrics["metrics"].get(metric_name)
    if m is None:
        raise KeyError(f"unknown metric {metric_name!r}; known: {sorted(metrics['metrics'])}")
    period_list = period_list or [tuple(x) for x in m.get("periods", [])] or PERIODS
    notes = lint(sql, m["requires"])
    periods = []
    if not any(level == "error" for level, _ in notes):
        for label, start, end in period_list:
            got, err = run(con, sql, start, end)
            ref, _ = run(con, m["reference_sql"], start, end)
            periods.append({"period": label, "candidate": got, "reference": ref, "match": err is None and got == ref, "error": err})
    matches = bool(periods) and all(p["match"] for p in periods)
    # A reference of zero or nothing in every period means the fixture does not
    # exercise this metric (wrong dates or tables), so a match proves nothing.
    empty = bool(periods) and all(p["reference"] in (None, 0) for p in periods)
    diagnosis = []
    if periods and not matches and not any(p["error"] for p in periods):
        for name, vsql in m["variants"].items():
            if all(run(con, vsql, s, e)[0] == p["candidate"] for (_, s, e), p in zip(period_list, periods)):
                diagnosis.append(name)
    return {
        "metric": metric_name,
        "definition": m["definition"],
        "verdict": ("inconclusive" if empty and matches else
                    "pass" if matches and not any(l == "error" for l, _ in notes) else "fail"),
        "periods": periods,
        "likely_bug": diagnosis,
        "lint": [{"level": l, "message": msg} for l, msg in notes],
    }


def to_markdown(res):
    L = [f"# Metric check: {res['metric']} - {res['verdict'].upper()}", "", f"> {res['definition']}", ""]
    if res["periods"]:
        L += ["| Period | Candidate | Reference | Match |", "|---|---|---|---|"]
        L += [f"| {p['period']} | {p['error'] or p['candidate']} | {p['reference']} | {'yes' if p['match'] else 'no'} |" for p in res["periods"]]
    if res["likely_bug"]:
        L += ["", "**Likely bug:** " + "; or ".join(res["likely_bug"])]
    L += ["", "## Static checks", ""] + ([f"- {x['level']}: {x['message']}" for x in res["lint"]] or ["- none"])
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--metric", required=True)
    p.add_argument("--sql", required=True, type=Path)
    p.add_argument("--metrics", type=Path, default=DEFAULT_METRICS)
    p.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    p.add_argument("--period", nargs=2, action="append", metavar=("START", "END"),
                   help="period to test, 'YYYY-MM-DD HH:MM:SS' IST, half-open; repeat for several "
                        "(default: the metric's own periods, else the bundled fixture's)")
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    plist = [(f"{s_} to {e_}", s_, e_) for s_, e_ in a.period] if a.period else None
    try:
        res = check(a.metric, messy.strip_fences(messy.read_text(a.sql)), json.loads(a.metrics.read_text()),
                    load_fixture(a.fixture), plist)
    except (KeyError, FileNotFoundError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return {"pass": 0, "fail": 1}.get(res["verdict"], 3)


if __name__ == "__main__":
    sys.exit(main())
