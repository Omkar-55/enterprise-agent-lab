#!/usr/bin/env python3
"""Check a file for personal data before it is shared with an AI model, a vendor or a wider team.

Scans a CSV or text file for emails, Indian mobile numbers, PAN, Aadhaar
(checked with its Verhoeff check digit), payment card numbers (checked with
the Luhn check), bank account numbers next to an IFSC, and dates of birth.
Each finding has a confidence: a value that passes its check and sits in a
column whose name fits is high; one that only looks right (a 16-digit number
that passes Luhn in a column called order_id) is low and is reported as
possible, not as certain. Values are never printed in full.

The destination's rules in assets/sharing_policy.json give a verdict:
  share         nothing found that the destination forbids
  redact_first  findings that must be masked first (--redact-out writes the masked copy)
  do_not_share  findings the destination does not take even masked, or low-confidence
                findings in a blocked type that a person has to look at

Standard library only.

Usage:
  pii_scan.py FILE --destination llm|vendor|internal [--redact-out masked.csv] [--policy sharing_policy.json] [--format json|md]
Exit code 0 share, 1 redact_first or do_not_share, 2 bad input.
"""
import argparse
import csv
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
     [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
     [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
     [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1], [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(digits):
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = D[c][P[i % 8][int(ch)]]
    return c == 0


def luhn_ok(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?<![\d-])(?:\+91[\s-]?|0)?([6-9]\d{4})[\s-]?(\d{5})(?![\d-])")
PAN = re.compile(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b")
AADHAAR = re.compile(r"(?<!\d)([2-9]\d{3})[\s-]?(\d{4})[\s-]?(\d{4})(?!\d)")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
ACCOUNT = re.compile(r"(?<!\d)\d{9,18}(?!\d)")
DOB_HINT = re.compile(r"\b(dob|date of birth|birth ?date|born)\b", re.I)
DATE = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\b")

HINTS = {"email": ("email", "mail"), "phone": ("phone", "mobile", "contact", "whatsapp"), "pan": ("pan",),
         "aadhaar": ("aadhaar", "aadhar", "uid"), "card": ("card", "pan_number", "cc"), "bank_account": ("account", "acct", "a/c"),
         "dob": ("dob", "birth")}
NOT_PERSONAL = ("order", "invoice", "txn", "transaction", "ticket", "sku", "id", "ref", "awb", "tracking")


def mask(kind, v):
    return f"[{kind.upper()}]"


def column_fits(kind, col):
    c = (col or "").lower()
    return any(h in c for h in HINTS[kind])


def column_against(col):
    c = (col or "").lower()
    return any(re.search(rf"(^|_){w}($|_)", c) for w in NOT_PERSONAL)


def scan_value(text, col):
    """Findings in one cell: (kind, start, end, confidence, why)."""
    out = []
    taken = []

    def add(kind, s, e, conf, why):
        if any(s < te and e > ts for ts, te in taken):
            return
        taken.append((s, e))
        out.append((kind, s, e, conf, why))

    for m in EMAIL.finditer(text):
        add("email", m.start(), m.end(), "high", "email address")
    for m in PAN.finditer(text):
        add("pan", m.start(), m.end(), "high" if m.group()[3] == "P" else "medium", "PAN format" + ("" if m.group()[3] == "P" else " (not an individual's PAN)"))
    for m in CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn_ok(digits):
            conf = "low" if column_against(col) and not column_fits("card", col) else "high"
            add("card", m.start(), m.end(), conf, "passes the Luhn check" + (" but the column looks like an id" if conf == "low" else ""))
    for m in AADHAAR.finditer(text):
        digits = "".join(m.groups())
        if verhoeff_ok(digits):
            conf = "low" if column_against(col) and not column_fits("aadhaar", col) else "high"
            add("aadhaar", m.start(), m.end(), conf, "12 digits that pass the Verhoeff check" + (" but the column looks like an id" if conf == "low" else ""))
    for m in PHONE.finditer(text):
        conf = "low" if column_against(col) and not column_fits("phone", col) else "high"
        add("phone", m.start(), m.end(), conf, "Indian mobile number" + (" pattern in an id column" if conf == "low" else ""))
    if IFSC.search(text) or column_fits("bank_account", col):
        for m in ACCOUNT.finditer(text):
            add("bank_account", m.start(), m.end(), "high" if column_fits("bank_account", col) else "medium",
                "account number" + (" next to an IFSC" if IFSC.search(text) else " in an account column"))
    if DOB_HINT.search(text) or column_fits("dob", col):
        for m in DATE.finditer(text):
            add("dob", m.start(), m.end(), "high", "date of birth")
    return out


def read_cells(path):
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    if Path(path).suffix.lower() == ".csv":
        rows = list(csv.reader(io.StringIO(raw)))
        if not rows:
            raise ValueError(f"{Path(path).name}: empty file")
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in rows[0]]
        cells = []
        for i, r in enumerate(rows[1:], start=2):
            for j, v in enumerate(r):
                cells.append((i, header[j] if j < len(header) else f"column {j + 1}", v))
        # the header itself can hold data when a file has none
        return "csv", rows, cells
    lines = raw.splitlines()
    return "text", lines, [(i, "", l) for i, l in enumerate(lines, start=1)]


def scan(path, destination, policy):
    if destination not in policy["destinations"]:
        raise ValueError(f"unknown destination {destination!r}; use one of {sorted(policy['destinations'])}")
    rules = policy["destinations"][destination]
    kind_file, rows, cells = read_cells(path)
    findings = []
    per_cell = defaultdict(list)
    for line, col, v in cells:
        for kind, s, e, conf, why in scan_value(v, col):
            findings.append({"line": line, "column": col, "kind": kind, "confidence": conf, "why": why,
                             "sample": v[s:e][:2] + "*" * max(0, (e - s) - 4) + v[s:e][-2:]})
            per_cell[(line, col)].append((s, e, kind))
    summary = defaultdict(lambda: {"high": 0, "medium": 0, "low": 0, "columns": set()})
    for f in findings:
        summary[f["kind"]][f["confidence"]] += 1
        if f["column"]:
            summary[f["kind"]]["columns"].add(f["column"])
    blocked = [k for k in summary if k in rules["block"] and (summary[k]["high"] or summary[k]["medium"])]
    unsure = [k for k in summary if k in rules["block"] and summary[k]["low"] and k not in blocked]
    to_redact = [k for k in summary if k in rules["redact"]]
    if blocked:
        verdict = "do_not_share"
    elif unsure:
        verdict = "do_not_share"
    elif to_redact:
        verdict = "redact_first"
    else:
        verdict = "share"
    reasons = ([f"{', '.join(sorted(blocked))} cannot go to {destination}, even masked; remove the column or the records"] if blocked else []) + \
              ([f"possible {', '.join(sorted(unsure))} that a person has to check before sharing (see the low-confidence findings)"] if unsure else []) + \
              ([f"mask {', '.join(sorted(to_redact))} first"] if to_redact and not blocked else [])
    return {"file": Path(path).name, "destination": destination, "verdict": verdict, "reasons": reasons,
            "summary": {k: {**{c: v[c] for c in ("high", "medium", "low")}, "columns": sorted(v["columns"])} for k, v in sorted(summary.items())},
            "findings": findings[:200], "findings_total": len(findings)}, (kind_file, rows, per_cell)


def redact(kind_file, rows, per_cell, kinds, out):
    def fix(v, spans):
        for s, e, k in sorted(spans, reverse=True):
            if k in kinds:
                v = v[:s] + mask(k, v[s:e]) + v[e:]
        return v
    if kind_file == "csv":
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in rows[0]]
        new = [rows[0]]
        for i, r in enumerate(rows[1:], start=2):
            new.append([fix(v, per_cell.get((i, header[j] if j < len(header) else f"column {j + 1}"), [])) for j, v in enumerate(r)])
        with open(out, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(new)
    else:
        Path(out).write_text("\n".join(fix(l, per_cell.get((i, ""), [])) for i, l in enumerate(rows, start=1)) + "\n", encoding="utf-8")


def to_md(res):
    L = [f"# Personal data check: {res['file']} to {res['destination']}", "", f"**Verdict:** {res['verdict'].replace('_', ' ')}", ""]
    L += [f"- {r}" for r in res["reasons"]]
    if res["summary"]:
        L += ["", "| Kind | Certain | Likely | Possible | Columns |", "|---|---|---|---|---|"]
        L += [f"| {k} | {v['high']} | {v['medium']} | {v['low']} | {', '.join(v['columns']) or '-'} |" for k, v in res["summary"].items()]
    low = [f for f in res["findings"] if f["confidence"] == "low"]
    if low:
        L += ["", "**Possible, check by hand:** " + "; ".join(f"line {f['line']} {f['column']}: {f['why']} ({f['sample']})" for f in low[:10])]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--destination", required=True)
    ap.add_argument("--redact-out")
    ap.add_argument("--policy", default=str(Path(__file__).resolve().parent.parent / "assets" / "sharing_policy.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        policy = json.loads(Path(a.policy).read_text())
        res, state = scan(a.file, a.destination, policy)
        if a.redact_out:
            if res["verdict"] == "do_not_share":
                res["redacted_copy"] = None
                res["reasons"].append("no masked copy written, because masking does not make this file safe for this destination")
            else:
                redact(*state, set(policy["destinations"][a.destination]["redact"]), a.redact_out)
                res["redacted_copy"] = Path(a.redact_out).name
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0 if res["verdict"] == "share" else 1


if __name__ == "__main__":
    sys.exit(main())
