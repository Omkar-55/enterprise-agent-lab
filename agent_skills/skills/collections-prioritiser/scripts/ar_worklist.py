#!/usr/bin/env python3
"""Accounts receivable collections worklist.

Ages open invoices into buckets, works out each customer's overdue balance,
credit-limit use and broken promises to pay, and ranks customers by a
priority score (overdue amount x age x risk weight). Disputed invoices go to a
separate queue for resolution, not chasing. Each customer gets the next action
from the dunning policy and a do-not-contact flag if they were contacted in
the last few days.

Standard library only.

Usage:
  collections.py invoices.csv --customers customers.csv --as-of 2026-12-29
                 [--policy collections_policy.json] [--format json|md]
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

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "collections_policy.json"


def read(path, required=(), what="file", need_rows=False):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in r]
        missing = [c for c in required if c not in (r.fieldnames or [])]
    if missing:
        raise ValueError(f"{Path(path).name}: missing columns {missing}")
    if need_rows and not rows:
        raise ValueError(f"{Path(path).name}: no {what} rows")
    return rows


def _amount(row, col, default=None):
    v = (row.get(col) or "").strip()
    if not v:
        if default is not None:
            return default
        raise ValueError(f"invoice {row.get('invoice_id')}: {col} is blank")
    try:
        return float(v)
    except ValueError:
        raise ValueError(f"invoice {row.get('invoice_id')}: {col} {v!r} is not a number") from None


def one_currency(rows, path):
    cur = sorted({(r.get("currency") or "").upper() for r in rows} - {""})
    if len(cur) > 1:
        raise ValueError(f"{Path(path).name}: amounts are in several currencies ({', '.join(cur)}); "
                         "run one currency at a time or convert first, so totals and priorities are not mixed")
    return cur[0] if cur else None


def bucket(days, pol):
    for lo, hi, name in pol["buckets"]:
        if lo <= days <= hi:
            return name
    return pol["buckets"][-1][2]


NO_WORDS = {"", "no", "n", "false", "0", "none", "-"}
YES_WORDS = {"yes", "y", "true", "1"}


def is_disputed(v, inv_id):
    t = (v or "").strip().lower()
    if t in NO_WORDS:
        return False
    if t in YES_WORDS or "disput" in t:
        return True
    raise ValueError(f"invoice {inv_id}: cannot tell whether disputed value {v!r} means yes or no")


def cid_key(v):
    return (v or "").strip().casefold()


def worklist(invoices, customers, pol, as_of):
    cust = {cid_key(c["customer_id"]): c for c in customers}
    warnings = []
    aging = defaultdict(float)
    per = defaultdict(lambda: {"open": 0.0, "overdue": 0.0, "oldest_days": 0, "weighted": 0.0, "disputed": [], "buckets": defaultdict(float), "invoices": []})
    for inv in invoices:
        open_amt = _amount(inv, "amount") - _amount(inv, "paid", 0.0)
        if open_amt < -0.005:
            warnings.append(f"invoice {inv['invoice_id']}: overpaid by {-open_amt:,.2f}; apply it as a credit or refund it. "
                            "It is not set against the customer's other invoices here")
        if open_amt <= 0.005:
            continue
        c_ = cust.get(cid_key(inv["customer_id"]))
        inv["customer_id"] = c_["customer_id"] if c_ else inv["customer_id"].strip()
        days = max(0, (as_of - parse_date(inv["due_date"], f"invoice {inv.get('invoice_id')} due_date")).days)
        b = bucket(days, pol)
        p = per[inv["customer_id"]]
        p["open"] += open_amt
        if is_disputed(inv.get("disputed"), inv["invoice_id"]):
            p["disputed"].append({"invoice_id": inv["invoice_id"], "amount": open_amt, "days_overdue": days})
            continue
        aging[b] += open_amt
        p["buckets"][b] += open_amt
        p["invoices"].append({"invoice_id": inv["invoice_id"], "open": open_amt, "days_overdue": days, "bucket": b})
        if days > 0:
            p["overdue"] += open_amt
            p["oldest_days"] = max(p["oldest_days"], days)
            p["weighted"] += open_amt * days
    rows = []
    for cid, p in per.items():
        c = cust.get(cid_key(cid), {})
        risk = c.get("risk", "medium")
        score = p["weighted"] * pol["risk_weight"].get(risk, 1.5) / 1e6
        flags = []
        limit = float(c["credit_limit"]) if c.get("credit_limit") else None
        if limit and p["open"] > limit:
            flags.append(f"over credit limit: open {p['open']:,.0f} vs limit {limit:,.0f}")
        ptp_raw = c.get("promise_to_pay_date")
        ptp = parse_date(ptp_raw, "promise_to_pay_date").isoformat() if ptp_raw else ""
        broken = False
        if ptp and parse_date(ptp, "promise_to_pay_date") < as_of and p["overdue"] >= float(c.get("promise_amount") or 0) * 0.99 > 0:
            broken = True
            flags.append(f"broken promise: {float(c['promise_amount']):,.0f} promised by {ptp}, not received")
        elif ptp and parse_date(ptp, "promise_to_pay_date") >= as_of:
            flags.append(f"promise to pay {float(c.get('promise_amount') or 0):,.0f} by {ptp}; wait")
        worst = bucket(p["oldest_days"], pol) if p["overdue"] else "current"
        action = pol["actions"].get(worst, "none") if p["overdue"] else "none"
        if broken and worst in ("1-30", "31-60"):
            action = pol["actions"]["61-90"]  # a broken promise escalates one step
        last = c.get("last_contact_date")
        last = parse_date(last, "last_contact_date").isoformat() if last else ""
        recent = bool(last) and (as_of - parse_date(last, "last_contact_date")).days < pol["do_not_contact_within_days"]
        if ptp and parse_date(ptp, "promise_to_pay_date") >= as_of:
            action = "wait for promised payment"
        rows.append({"customer_id": cid, "name": c.get("name", ""), "risk": risk, "open": round(p["open"], 2), "overdue": round(p["overdue"], 2),
                     "oldest_days_overdue": p["oldest_days"], "worst_bucket": worst, "priority_score": round(score, 2),
                     "next_action": action, "contacted_recently": recent, "flags": flags,
                     "disputed": p["disputed"], "buckets": dict(p["buckets"]), "invoices": p["invoices"],
                     "avg_days_late_12m": float(c["avg_days_late_12m"]) if c.get("avg_days_late_12m") else None})
    rows.sort(key=lambda r: -r["priority_score"])
    total_open = sum(r["open"] for r in rows)
    disputed = [dict(d, customer_id=r["customer_id"]) for r in rows for d in r["disputed"]]
    order = [b[2] for b in pol["buckets"]]
    return {"as_of": as_of.isoformat(), "total_open": round(total_open, 2),
            "aging": {b: round(aging.get(b, 0.0), 2) for b in order},
            "overdue_share": round(sum(r["overdue"] for r in rows) / total_open, 3) if total_open else 0,
            "worklist": rows, "dispute_queue": disputed, **({"data_warnings": warnings} if warnings else {})}


def to_markdown(res):
    L = [f"# Collections worklist, {res['as_of']}", "", f"Open receivables {res['total_open']:,.0f}; {res['overdue_share']:.0%} overdue.", "",
         "| Bucket | " + " | ".join(res["aging"]) + " |", "|---" * (len(res["aging"]) + 1) + "|",
         "| Amount | " + " | ".join(f"{v:,.0f}" for v in res["aging"].values()) + " |", "",
         "| Priority | Customer | Overdue | Oldest (days) | Next action | Notes |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(res["worklist"], 1):
        notes = list(r["flags"]) + (["contacted in the last few days; hold off"] if r["contacted_recently"] else [])
        L.append(f"| {i} | {r['customer_id']} {r['name']} ({r['risk']}) | {r['overdue']:,.0f} | {r['oldest_days_overdue']} | {r['next_action']} | {'; '.join(notes) or '-'} |")
    if res["dispute_queue"]:
        L += ["", "## Disputes (resolve, do not chase)", ""] + [f"- {d['customer_id']} {d['invoice_id']}: {d['amount']:,.0f}, {d['days_overdue']} days past due" for d in res["dispute_queue"]]
    for w_ in res.get("data_warnings", []):
        L += ["", f"**Check:** {w_}"]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("invoices", type=Path)
    p.add_argument("--customers", type=Path, required=True)
    p.add_argument("--as-of", required=True)
    p.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        invoices = read(a.invoices, ("invoice_id", "customer_id", "due_date", "amount"), "invoice", need_rows=True)
        one_currency(invoices, a.invoices)
        customers = read(a.customers, ("customer_id",))
        res = worklist(invoices, customers, json.loads(a.policy.read_text()), parse_date(a.as_of, "--as-of"))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
