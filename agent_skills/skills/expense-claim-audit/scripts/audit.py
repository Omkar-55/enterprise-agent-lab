#!/usr/bin/env python3
"""Expense claim audit against a travel and expense policy.

Per claim: daily limits by grade (summed per employee, day and category),
per-attendee limits, missing receipts above the threshold, items that are not
reimbursable (alcohol, fines, spa...), missing pre-approval, late submission,
weekend spend in categories that need a business reason, and duplicates (same
employee, date, amount and merchant). Also detects split claims: several
claims at the same merchant on the same day that together break a limit each
one stays under. Each claim gets approve, query or reject, with the amount to
recover or hold.

Standard library only.

Usage:
  audit.py claims.csv [--policy expense_policy.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path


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

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "expense_policy.json"
REQUIRED = ["claim_id", "employee_id", "grade", "expense_date", "category", "amount", "merchant"]


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        missing = [c for c in REQUIRED if c not in (r.fieldnames or [])]
        if missing:
            raise ValueError(f"{Path(path).name}: missing columns {missing}")
        rows = [{k: (v or "").strip() for k, v in row.items()} for row in r]
    for row in rows:
        # g2, G 2 and G2 are one grade; Local Transport and local-transport one category
        row["grade"] = re.sub(r"[^A-Za-z0-9]", "", row["grade"]).upper()
        row["category"] = re.sub(r"[^a-z0-9]+", "_", row["category"].lower()).strip("_")
    return rows


MERCHANT_STOP = {"the", "pvt", "private", "ltd", "limited", "llp", "inc", "co", "company", "m", "s"}


def merchant_key(name):
    """The Harbour Inn, Harbour Inn. and Harbour Inn Pvt Ltd are one merchant; Lake View and Lakeview too."""
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in MERCHANT_STOP]
    return "".join(words)


def audit(claims, pol):
    res = {c["claim_id"]: {"claim_id": c["claim_id"], "employee_id": c["employee_id"], "category": c["category"],
                           "amount": float(c["amount"]), "findings": [], "hold": 0.0} for c in claims}

    def find(cid, sev, code, detail, hold=0.0):
        res[cid]["findings"].append({"severity": sev, "code": code, "detail": detail})
        res[cid]["hold"] = max(res[cid]["hold"], round(hold, 2))

    seen = {}
    for c in claims:
        cid, amt = c["claim_id"], float(c["amount"])
        d = date.fromisoformat(c["expense_date"])
        text = f"{c.get('description', '')} {c['merchant']}".lower()
        grades = {g for lim in pol["daily_limits"].values() for g in lim}
        if c["grade"] not in grades:
            find(cid, "query", "UNKNOWN_GRADE", f"grade {c['grade']!r} is not in the policy ({', '.join(sorted(grades))}); "
                                                "limits could not be checked", amt)
        known = pol.get("categories")
        if known and c["category"] not in known:
            find(cid, "query", "UNKNOWN_CATEGORY", f"category {c['category']!r} is not in the policy; ask which category it is "
                                                   f"({', '.join(known)}) before applying limits", amt)
        if amt > pol["receipt_required_above"] and c.get("receipt", "").lower() not in ("yes", "y", "true"):
            find(cid, "query", "NO_RECEIPT", f"no receipt for {amt:,.0f} (required above {pol['receipt_required_above']})", amt)
        for kw in pol["not_reimbursable_keywords"]:
            if kw in text:
                find(cid, "query", "NOT_REIMBURSABLE", f"mentions '{kw}'; that part is not reimbursable, ask for an itemised bill")
                break
        if c["category"] in pol.get("requires_preapproval", []) and not c.get("preapproval_id"):
            find(cid, "query", "NO_PREAPPROVAL", f"{c['category']} needs pre-approval", amt)
        if c.get("submitted_date"):
            late = (date.fromisoformat(c["submitted_date"]) - d).days
            if late > pol["submit_within_days"]:
                find(cid, "query", "LATE_SUBMISSION", f"submitted {late} days after the expense (limit {pol['submit_within_days']})")
        if d.weekday() >= 5 and c["category"] not in pol.get("weekend_allowed_categories", []) and not c.get("trip_id"):
            find(cid, "query", "WEEKEND_EXPENSE", f"{c['category']} on a {d.strftime('%A')} with no trip; ask for the business reason")
        per = pol.get("per_claim_limits", {}).get(c["category"])
        if per and per.get("per_attendee"):
            n = int(c.get("attendees") or 1)
            cap = per["per_attendee"] * n
            if amt > cap:
                find(cid, "query", "OVER_PER_ATTENDEE", f"{amt:,.0f} for {n} attendees is over {cap:,.0f} ({per['per_attendee']:,} each)", amt - cap)
        key = (c["employee_id"], c["expense_date"], round(amt, 2), merchant_key(c["merchant"]))
        if key in seen:
            find(cid, "reject", "DUPLICATE", f"same employee, date, amount and merchant as {seen[key]}", amt)
        else:
            seen[key] = cid

    # daily limits per employee/day/category; then splits
    groups = defaultdict(list)
    for c in claims:
        if res[c["claim_id"]]["findings"] and any(f["code"] == "DUPLICATE" for f in res[c["claim_id"]]["findings"]):
            continue
        groups[(c["employee_id"], c["expense_date"], c["category"])].append(c)
    for (emp, d, cat), cs in groups.items():
        lim = pol["daily_limits"].get(cat, {}).get(cs[0]["grade"])
        if lim is None:
            continue
        total = sum(float(c["amount"]) for c in cs)
        if total > lim:
            over = total - lim
            if len(cs) > 1 and all(float(c["amount"]) <= lim for c in cs):
                merchants = {c["merchant"].lower() for c in cs}
                code = "SPLIT_CLAIM" if len(merchants) == 1 else "OVER_DAILY_LIMIT"
                detail = (f"{len(cs)} claims at {cs[0]['merchant']} on {d} total {total:,.0f}; each is under the {lim:,} daily {cat} limit"
                          if code == "SPLIT_CLAIM" else f"{cat} on {d} totals {total:,.0f} vs daily limit {lim:,}")
            else:
                code, detail = "OVER_DAILY_LIMIT", f"{cat} on {d} totals {total:,.0f} vs daily limit {lim:,}"
            for c in cs:
                find(c["claim_id"], "query", code, detail, over / len(cs) if code == "SPLIT_CLAIM" else over * float(c["amount"]) / total)

    out = []
    for r in res.values():
        sev = {f["severity"] for f in r["findings"]}
        r["decision"] = "reject" if "reject" in sev else ("query" if sev else "approve")
        r["pay_now"] = round(r["amount"] - r["hold"], 2) if r["decision"] != "reject" else 0.0
        out.append(r)
    summary = {"claims": len(out), "total": round(sum(r["amount"] for r in out), 2),
               "approve": sum(r["decision"] == "approve" for r in out), "query": sum(r["decision"] == "query" for r in out),
               "reject": sum(r["decision"] == "reject" for r in out),
               "held_or_rejected_amount": round(sum(r["amount"] - r["pay_now"] for r in out), 2)}
    return {"summary": summary, "claims": out}


def to_markdown(res, cur):
    s = res["summary"]
    L = ["# Expense audit", "", f"{s['claims']} claims, {cur} {s['total']:,.0f}. Approve {s['approve']}, query {s['query']}, reject {s['reject']}; "
         f"{cur} {s['held_or_rejected_amount']:,.0f} held or rejected.", "",
         "| Claim | Employee | Category | Amount | Decision | Pay now | Findings |", "|---|---|---|---|---|---|---|"]
    for r in res["claims"]:
        fs = "; ".join(f"{f['code']}: {f['detail']}" for f in r["findings"]) or "-"
        L.append(f"| {r['claim_id']} | {r['employee_id']} | {r['category']} | {r['amount']:,.0f} | {r['decision']} | {r['pay_now']:,.0f} | {fs} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("claims", type=Path)
    p.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        pol = json.loads(a.policy.read_text())
        res = audit(read(a.claims), pol)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, pol.get("currency", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
