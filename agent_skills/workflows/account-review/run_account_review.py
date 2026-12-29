#!/usr/bin/env python3
"""Account review: one plan per customer from customer health and receivables.

Customer success and collections often work the same account without knowing
it: a dunning email lands in the middle of a renewal save, or an expansion is
pitched to a customer 60 days late on payment. This workflow chains two skills
and gives each account one owner and one next step.

1. collections-prioritiser ages the open invoices (overdue amount, oldest days
   overdue, broken promises, disputes).
2. The oldest days overdue per customer is written into the account data, so
   the billing part of the health score uses receivables, not a stale CRM field.
3. customer-health-score scores each account and lists renewal risk and
   expansion candidates.
4. This script joins them into one plan per account:

   joint_save          red or amber, renewing soon, and overdue or disputed:
                       the account owner leads, automated dunning pauses, the
                       payment plan and the dispute are part of the renewal talk
   save_play           red or amber, nothing overdue: the account owner's save play
   collect_first       an expansion candidate with money more than 30 days overdue:
                       collect before pitching more seats
   expand              an expansion candidate, paid up
   collect             healthy, overdue: the normal collections step
   monitor             nothing to do this week

Usage:
  run_account_review.py [--data DIR] --as-of 2026-12-29 [--format json|md]
"""
import argparse
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"


def run_skill(skill, script, args):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in (0, 1) or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def review(data, as_of):
    ar = run_skill("collections-prioritiser", "ar_worklist.py", [
        str(data / "invoices.csv"), "--customers", str(data / "customers.csv"), "--as-of", as_of])
    by_cust = {w["customer_id"]: w for w in ar["worklist"]}
    disputes = {}
    for x in ar["dispute_queue"]:
        disputes[x["customer_id"]] = disputes.get(x["customer_id"], 0) + x["amount"]

    with open(data / "accounts.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    with tempfile.TemporaryDirectory() as tmp:
        merged = Path(tmp) / "accounts_with_ar.csv"
        cols = list(rows[0].keys()) + (["invoice_days_overdue"] if "invoice_days_overdue" not in rows[0] else [])
        with open(merged, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in rows:
                r["invoice_days_overdue"] = str(by_cust.get(r["account_id"], {}).get("oldest_days_overdue", 0))
                w.writerow(r)
        health = run_skill("customer-health-score", "health.py", [str(merged), "--as-of", as_of])

    risk = set(health["renewal_risk"])
    expand = set(health["expansion_candidates"])
    plans = []
    for a in health["accounts"]:
        cid = a["account_id"]
        w = by_cust.get(cid, {})
        overdue, days = w.get("overdue", 0.0), w.get("oldest_days_overdue", 0)
        disputed = disputes.get(cid, 0.0)
        p = {"account_id": cid, "name": a["name"], "arr": a["arr"], "tier": a["tier"], "score": a["score"],
             "days_to_renewal": a["days_to_renewal"], "overdue": overdue, "oldest_days_overdue": days,
             "disputed": disputed, "health_drags": a["top_drags"], "collections_flags": w.get("flags", [])}
        if cid in risk and (overdue > 0 or disputed > 0):
            p["plan"], p["owner"] = "joint_save", "account owner"
            p["next_step"] = ("pause automated reminders; one call led by the account owner with finance on the line, "
                              "covering the save plan, a payment date for the overdue amount"
                              + (" and the disputed invoice" if disputed else ""))
        elif cid in risk or a["tier"] in ("red", "amber") and a["days_to_renewal"] is not None and a["days_to_renewal"] <= 90:
            p["plan"], p["owner"] = "save_play", "account owner"
            p["next_step"] = "save play on the biggest drags: " + "; ".join(a["top_drags"][:2])
        elif cid in expand and days > 30:
            p["plan"], p["owner"] = "collect_first", "collections, then account owner"
            p["next_step"] = f"collect {overdue:,.0f} ({days} days overdue) before the expansion conversation"
        elif cid in expand:
            p["plan"], p["owner"] = "expand", "account owner"
            p["next_step"] = "expansion conversation: seats nearly full and paid up"
        elif overdue > 0:
            p["plan"], p["owner"] = "collect", "collections"
            p["next_step"] = w.get("next_action", "reminder")
        else:
            p["plan"], p["owner"], p["next_step"] = "monitor", "account owner", "no action this week"
        plans.append(p)
    order = ["joint_save", "save_play", "collect_first", "collect", "expand", "monitor"]
    plans.sort(key=lambda p: (order.index(p["plan"]), -p["arr"]))
    return {
        "as_of": as_of,
        "arr_in_joint_save": sum(p["arr"] for p in plans if p["plan"] == "joint_save"),
        "overdue_on_at_risk_accounts": sum(p["overdue"] + p["disputed"] for p in plans if p["plan"] in ("joint_save", "save_play")),
        "total_overdue": sum(p["overdue"] for p in plans),
        "plans": plans,
    }


def to_md(res):
    L = [f"# Account review, {res['as_of']}", "",
         f"{res['arr_in_joint_save']:,.0f} ARR needs a joint save with finance; "
         f"{res['overdue_on_at_risk_accounts']:,.0f} overdue or disputed sits on at-risk accounts "
         f"(of {res['total_overdue']:,.0f} overdue in total).", "",
         "| Account | ARR | Health | Renews in | Overdue | Plan | Next step | Why |", "|---|---|---|---|---|---|---|---|"]
    for p in res["plans"]:
        od = f"{p['overdue']:,.0f} ({p['oldest_days_overdue']}d)" if p["overdue"] else "-"
        if p["disputed"]:
            od += f", {p['disputed']:,.0f} disputed"
        L.append(f"| {p['name']} | {p['arr']:,.0f} | {p['tier']} {p['score']} | {p['days_to_renewal']}d | {od} | "
                 f"{p['plan']} | {p['next_step']} | {'; '.join((p['health_drags'][:1] if p['tier'] != 'green' else []) + p['collections_flags']) or '-'} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = review(Path(a.data), a.as_of)
    except (RuntimeError, OSError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
