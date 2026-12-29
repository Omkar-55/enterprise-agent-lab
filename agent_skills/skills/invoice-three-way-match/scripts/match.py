#!/usr/bin/env python3
"""Three-way match for accounts payable: purchase order vs goods receipt vs invoice.

For every invoice line, checks that a PO line exists for the same vendor, the
price matches the PO within tolerance, the tax rate matches, and the quantity
billed (counting earlier invoices against the same PO line) does not exceed
what was received or ordered. Also catches duplicate invoices and header totals
that do not add up. Each invoice gets a decision: approve, or hold with the
reasons and the amount at risk.

Standard library only.

Usage:
  match.py --pos pos.csv --grns grns.csv --invoices invoices.csv
           [--policy match_policy.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%Y/%m/%d", "%d-%B-%Y", "%d %B %Y")


def parse_date(s, what="date"):
    """Dates as exports write them: ISO (with or without a time), or day first
    (DD/MM/YYYY, DD-Mon-YYYY). Month-first dates are not guessed."""
    s = (s or "").strip()
    if not s:
        raise ValueError(f"{what} is blank")
    if len(s) > 10 and s[4:5] == "-" and s[10:11] in ("T", " "):
        s = s[:10]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{what} {s!r} is not a date this script reads; use YYYY-MM-DD or DD/MM/YYYY")

_NUM_WITH_COMMAS = re.compile(r"-?\d{1,3}(,\d{2,3})+(\.\d+)?")
_PLAIN_NUM = re.compile(r"\d+(\.\d+)?")
_CURRENCY_MARK = re.compile(r"^(?:rs\.?|inr|usd|\u20b9|\$|\u20ac|\u00a3)\s*", re.I)


class CleanDictReader(csv.DictReader):
    """csv.DictReader for real exports: headers like ' Invoice Date ' become
    'invoice_date', cells are trimmed, grouped numbers like 1,20,000.50 lose
    their commas, (1,200) becomes -1200, a leading currency mark (Rs., INR, a
    rupee or dollar sign) is dropped from amounts, and blank rows and header
    rows repeated mid-file (two exports pasted together) are skipped."""

    @property
    def fieldnames(self):
        names = csv.DictReader.fieldnames.fget(self)
        if not names:
            return names
        return [re.sub(r"[\s\-]+", "_", (h or "").strip().lower()) for h in names]

    @fieldnames.setter
    def fieldnames(self, value):
        csv.DictReader.fieldnames.fset(self, value)

    def __next__(self):
        while True:
            row = super().__next__()
            cells = [v.strip() if isinstance(v, str) else "" for v in row.values()]
            if not any(cells):
                continue
            if [re.sub(r"[\s\-]+", "_", c.lower()) for c in cells[:len(self.fieldnames)]] == self.fieldnames:
                continue
            break
        out = {}
        for k, v in row.items():
            if isinstance(v, str):
                v = v.strip()
                neg = v.startswith("(") and v.endswith(")")
                core = v[1:-1].strip() if neg else v
                bare = _CURRENCY_MARK.sub("", core, count=1).strip()
                if bare != core and (_NUM_WITH_COMMAS.fullmatch(bare) or _PLAIN_NUM.fullmatch(bare)):
                    core = bare
                    v = core if not neg else v
                if _NUM_WITH_COMMAS.fullmatch(core) or (neg and _PLAIN_NUM.fullmatch(core)):
                    v = ("-" if neg else "") + core.replace(",", "")
            out[k] = v
        return out

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "match_policy.json"


class InputError(ValueError):
    pass


def read(path, required):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        missing = [c for c in required if c not in (r.fieldnames or [])]
        if missing:
            raise InputError(f"{Path(path).name}: missing columns {missing}")
        return [row for row in r if any((v or "").strip() for v in row.values())]


def num(v, what):
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        raise InputError(f"{what}: not a number: {v!r}") from None


def line_no(v):
    """PO line numbers as one system writes them: 1, 1.0 (Excel) and 001 are the same line."""
    v = str(v).strip()
    return str(int(float(v))) if re.fullmatch(r"\d+(\.0+)?", v) else v


def rate(v, what):
    """Tax rate as a fraction; 18% and 18 % become 0.18. A bare 18 is left as is and will not match the PO."""
    t = str(v).strip()
    if t.endswith("%"):
        return num(t[:-1], what) / 100
    return num(t, what)


SUMMARY_ROW = re.compile(r"^(grand\s*total|sub\s*-?total|total|page\s+\d+(\s+of\s+\d+)?)\b", re.I)


def drop_summary_rows(rows):
    """Totals and page-footer rows exported under the invoice list: no PO, id like 'Total' or 'Page 1 of 2'."""
    keep, skipped = [], []
    for r in rows:
        if not (r.get("po_id") or "").strip() and SUMMARY_ROW.match((r.get("invoice_id") or "").strip()):
            skipped.append(r["invoice_id"].strip())
        else:
            keep.append(r)
    return keep, skipped


def norm_inv_no(s):
    """INV/001, inv-1 and INV 0001 all become INV1."""
    s = re.sub(r"\d+", lambda m: str(int(m.group())), s.upper())
    return "".join(ch for ch in s if ch.isalnum())


def _need_rows(rows, path):
    if not rows:
        raise InputError(f"{Path(path).name}: no invoice rows")
    return rows


def match(pos, grns, invoices, policy):
    po_lines = {}
    for r in pos:
        key = (r["po_id"].strip(), line_no(r["po_line"]))
        po_lines[key] = {"vendor": r["vendor"].strip(), "sku": r.get("sku", ""), "qty": num(r["qty"], f"PO {key}"),
                         "unit_price": num(r["unit_price"], f"PO {key}"), "tax_rate": rate(r["tax_rate"], f"PO {key}"),
                         "currency": (r.get("currency") or "").strip().upper()}
    received = defaultdict(float)
    for r in grns:
        received[(r["po_id"].strip(), line_no(r["po_line"]))] += num(r["qty_received"], f"GRN {r.get('grn_id')}")

    by_inv = defaultdict(list)
    for r in invoices:
        by_inv[(r["vendor"].strip(), r["invoice_id"].strip())].append(r)

    billed = defaultdict(float)  # running quantity billed per PO line, in invoice-date order
    seen_numbers = {}
    seen_amounts = []
    results = []
    order = sorted(by_inv.items(), key=lambda kv: (parse_date(kv[1][0]["invoice_date"], f"invoice {kv[0][1]} invoice_date"), kv[0][1]))
    for (vendor, inv_id), lines in order:
        inv_date = parse_date(lines[0]["invoice_date"], f"invoice {inv_id} invoice_date")
        issues, line_results, line_sum, at_risk = [], [], 0.0, 0.0
        for r in lines:
            key = (r["po_id"].strip(), line_no(r["po_line"]))
            qty = num(r["qty"], f"invoice {inv_id}")
            price = num(r["unit_price"], f"invoice {inv_id}")
            tax = rate(r["tax_rate"], f"invoice {inv_id}")
            amount = round(qty * price * (1 + tax), 2)
            line_sum += amount
            li = []
            line_risk = 0.0
            po = po_lines.get(key)
            cur = (r.get("currency") or "").strip().upper()
            if po is not None and cur and po["currency"] and cur != po["currency"]:
                li.append(("CURRENCY_MISMATCH", f"invoiced in {cur}, PO {key[0]} is in {po['currency']}"))
                line_risk = amount
            if po is None:
                li.append(("NO_PO", f"PO line {key[0]}/{key[1]} not found"))
                line_risk = amount
            else:
                if po["vendor"].lower() != vendor.lower():
                    li.append(("VENDOR_MISMATCH", f"PO {key[0]} is with {po['vendor']}, invoice is from {vendor}"))
                    line_risk = amount
                tol = max(policy["price_tolerance_abs"], po["unit_price"] * policy["price_tolerance_pct"])
                if abs(price - po["unit_price"]) > tol:
                    diff = (price - po["unit_price"]) * qty * (1 + tax)
                    li.append(("PRICE_VARIANCE", f"billed {price:,.2f}/unit vs PO {po['unit_price']:,.2f} ({diff:+,.2f} on this line)"))
                    line_risk = max(line_risk, abs(diff))
                if abs(tax - po["tax_rate"]) > 1e-9:
                    li.append(("TAX_MISMATCH", f"tax {tax:.0%} vs PO {po['tax_rate']:.0%}"))
                    line_risk = max(line_risk, abs(tax - po["tax_rate"]) * qty * price)
                rec = received.get(key, 0.0)
                prior = billed[key]
                if rec == 0:
                    li.append(("NO_RECEIPT", "nothing received against this PO line"))
                    line_risk = amount
                elif prior + qty > rec * (1 + policy["qty_tolerance_pct"]) + 1e-9:
                    over = min(qty, prior + qty - rec)
                    li.append(("QTY_OVER_RECEIPT", f"billed {prior + qty:g} so far vs {rec:g} received"))
                    line_risk = max(line_risk, over * price * (1 + tax))
                if prior + qty > po["qty"] + 1e-9:
                    li.append(("QTY_OVER_PO", f"billed {prior + qty:g} so far vs {po['qty']:g} ordered"))
                billed[key] += qty
            at_risk += min(line_risk, amount)
            issues += li
            line_results.append({"po_id": key[0], "po_line": key[1], "qty": qty, "unit_price": price, "amount": amount,
                                 "amount_at_risk": round(min(line_risk, amount), 2), "issues": [c for c, _ in li]})
        total = num(lines[0].get("invoice_total") or line_sum, f"invoice {inv_id} total")
        if abs(total - line_sum) > policy["total_tolerance_abs"]:
            issues.append(("TOTAL_MISMATCH", f"header total {total:,.2f} vs lines {line_sum:,.2f}"))
            at_risk = total
        # duplicates: same vendor + same invoice number (normalised), or same vendor + same total within window
        nk = (vendor.lower(), norm_inv_no(inv_id))
        if nk in seen_numbers:
            issues.append(("DUPLICATE_NUMBER", f"same number as {seen_numbers[nk]}"))
            at_risk = total
        else:
            seen_numbers[nk] = inv_id
        for v, amt, d, other in seen_amounts:
            if v == vendor.lower() and abs(amt - total) < 0.01 and abs((inv_date - d).days) <= policy["duplicate_window_days"] \
                    and other != inv_id and not any(c == "DUPLICATE_NUMBER" for c, _ in issues):
                issues.append(("POSSIBLE_DUPLICATE", f"same amount as {other} on {d.isoformat()}"))
                at_risk = total
                break
        seen_amounts.append((vendor.lower(), total, inv_date, inv_id))
        if not issues and total > policy["auto_approve_limit"]:
            issues.append(("ABOVE_AUTO_APPROVE_LIMIT", f"{total:,.0f} needs a second approver"))
        decision = "approve" if not issues else "hold"
        results.append({"invoice_id": inv_id, "vendor": vendor, "invoice_date": inv_date.isoformat(), "total": round(total, 2),
                        "currency": (lines[0].get("currency") or "").strip().upper() or None,
                        "decision": decision, "amount_at_risk": round(min(at_risk, total), 2) if issues else 0.0,
                        "pay_now_if_partial_release": round(total - min(at_risk, total), 2) if issues else round(total, 2),
                        "issues": [{"code": c, "detail": d} for c, d in issues], "lines": line_results})
    summary = {
        "invoices": len(results),
        "approve": sum(r["decision"] == "approve" for r in results),
        "hold": sum(r["decision"] == "hold" for r in results),
        "approve_value": round(sum(r["total"] for r in results if r["decision"] == "approve"), 2),
        "hold_value": round(sum(r["total"] for r in results if r["decision"] == "hold"), 2),
        "issue_counts": {},
    }
    currencies = sorted({r["currency"] for r in results if r["currency"]})
    if len(currencies) > 1:
        # totals across currencies mean nothing; report each currency on its own
        summary["approve_value"] = summary["hold_value"] = None
        summary["values_by_currency"] = {c: {d + "_value": round(sum(r["total"] for r in results if r["currency"] == c and r["decision"] == d), 2)
                                             for d in ("approve", "hold")} for c in currencies}
    for r in results:
        for i in r["issues"]:
            summary["issue_counts"][i["code"]] = summary["issue_counts"].get(i["code"], 0) + 1
    summary["issue_counts"] = dict(sorted(summary["issue_counts"].items()))
    return {"summary": summary, "invoices": results}


def to_markdown(res, cur):
    s = res["summary"]
    if s.get("values_by_currency"):
        money = "; ".join(f"{c}: approve {v['approve_value']:,.0f}, hold {v['hold_value']:,.0f}" for c, v in s["values_by_currency"].items())
        head = f"**Approve:** {s['approve']} invoices  **Hold:** {s['hold']} invoices ({money})"
    else:
        head = f"**Approve:** {s['approve']} invoices, {cur} {s['approve_value']:,.0f}  **Hold:** {s['hold']} invoices, {cur} {s['hold_value']:,.0f}"
    L = [f"# Three-way match", "", head, "",
         "| Invoice | Vendor | Total | Decision | At risk | Issues |", "|---|---|---|---|---|---|"]
    for r in res["invoices"]:
        iss = "; ".join(f"{i['code']}: {i['detail']}" for i in r["issues"]) or "-"
        L.append(f"| {r['invoice_id']} | {r['vendor']} | {r['total']:,.2f} | {r['decision']} | {r['amount_at_risk']:,.2f} | {iss} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pos", required=True, type=Path)
    p.add_argument("--grns", required=True, type=Path)
    p.add_argument("--invoices", required=True, type=Path)
    p.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        policy = json.loads(a.policy.read_text())
        inv_rows, skipped = drop_summary_rows(
            read(a.invoices, ["invoice_id", "vendor", "invoice_date", "po_id", "po_line", "qty", "unit_price", "tax_rate"]))
        res = match(read(a.pos, ["po_id", "po_line", "vendor", "qty", "unit_price", "tax_rate"]),
                    read(a.grns, ["po_id", "po_line", "qty_received"]),
                    _need_rows(inv_rows, a.invoices), policy)
        if skipped:
            res["skipped_rows"] = skipped
    except (InputError, FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, policy.get("currency", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
