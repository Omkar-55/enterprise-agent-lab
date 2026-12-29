#!/usr/bin/env python3
"""Weekly payment run: chains two skills into one decision per invoice.

1. vendor-onboarding-checks clears the new vendors that sent invoices.
2. invoice-three-way-match checks every invoice against its PO and receipt.
3. This script joins the two with the vendor master, works out each invoice's
   due date (MSME suppliers: agreed terms capped at 45 days from acceptance,
   taken here as the later of invoice date and goods receipt), and proposes:

   pay              matched, vendor active, due within the run horizon
   pay_after_check  as pay, but the first payment to a newly created vendor:
                    confirm the bank account (penny drop and a call-back)
   schedule         matched and cleared, not yet due
   hold_match       three-way match exception (amount at risk, partial release)
   hold_vendor      new vendor needs review
   block            vendor rejected, on a watchlist, or not a known vendor

MSME invoices that are unpaid and past or near their legal due date are listed
separately, because late payment to MSME suppliers carries statutory interest.
The output is a proposal for a person to approve; nothing is paid.

Usage:
  run_payment_run.py [--data DIR] --run-date 2027-01-08 [--horizon-days 7] [--format json|md]
"""
import argparse
import csv
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"
MSME_MAX_DAYS = 45


def run_skill(skill, script, args):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in (0, 1) or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def key(name):
    return " ".join(name.lower().replace(".", " ").split())


def d(s):
    return date.fromisoformat(s[:10]) if s else None


def payment_run(data, run_date, horizon):
    vendors_check = run_skill("vendor-onboarding-checks", "check_vendors.py", [
        str(data / "vendor_requests.csv"), "--master", str(data / "vendor_master.csv"),
        "--watchlist", str(data / "watchlist.csv")])
    match = run_skill("invoice-three-way-match", "match.py", [
        "--pos", str(data / "pos.csv"), "--grns", str(data / "grns.csv"), "--invoices", str(data / "invoices.csv")])

    vendors = {}
    for m in read(data / "vendor_master.csv"):
        vendors[key(m["legal_name"])] = {"state": "active", "terms": int(m.get("payment_terms_days") or 30),
                                         "msme": bool(m.get("udyam")), "id": m["vendor_id"]}
    req = {r["request_id"]: r for r in read(data / "vendor_requests.csv")}
    for v in vendors_check["vendors"]:
        r = req[v["request_id"]]
        codes = {f["code"] for f in v["findings"]}
        state = {"ready": "new_ready", "needs_review": "new_review", "reject": "rejected"}[v["status"]]
        if "WATCHLIST_HIT" in codes:
            state = "watchlist"
        vendors[key(v["legal_name"])] = {"state": state, "terms": int(r.get("payment_terms_days") or 30),
                                         "msme": bool(r.get("udyam")), "id": v["request_id"],
                                         "findings": [f"{f['code']}: {f['detail']}" for f in v["findings"]]}

    receipt = {}
    for g in read(data / "grns.csv"):
        k = (g["po_id"], g["po_line"])
        receipt[k] = max(receipt.get(k, date.min), d(g["received_date"]))
    inv_lines = {}
    for r in read(data / "invoices.csv"):
        inv_lines.setdefault(r["invoice_id"], []).append((r["po_id"], r["po_line"]))

    horizon_end = run_date + timedelta(days=horizon)
    out, msme_alerts = [], []
    for inv in match["invoices"]:
        v = vendors.get(key(inv["vendor"]))
        idate = d(inv["invoice_date"])
        accepted = max([idate] + [receipt[k] for k in inv_lines.get(inv["invoice_id"], []) if k in receipt])
        if v:
            terms = min(v["terms"], MSME_MAX_DAYS) if v["msme"] else v["terms"]
            due = (accepted if v["msme"] else idate) + timedelta(days=terms)
        else:
            terms, due = None, None
        row = {"invoice_id": inv["invoice_id"], "vendor": inv["vendor"], "total": inv["total"],
               "vendor_state": v["state"] if v else "unknown", "msme": bool(v and v["msme"]),
               "due_date": due.isoformat() if due else None, "reasons": []}
        if not v:
            row["action"] = "block"
            row["reasons"].append("vendor is not in the vendor master or this week's onboarding requests")
        elif v["state"] in ("rejected", "watchlist"):
            row["action"] = "block"
            row["reasons"] += v["findings"]
        elif inv["decision"] == "hold":
            row["action"] = "hold_match"
            row["amount_at_risk"] = inv["amount_at_risk"]
            row["partial_release_possible"] = inv.get("pay_now_if_partial_release", 0)
            row["reasons"] += [f"{i['code']}: {i['detail']}" for i in inv["issues"]]
        elif v["state"] == "new_review":
            row["action"] = "hold_vendor"
            row["reasons"] += v["findings"]
        elif due > horizon_end:
            row["action"] = "schedule"
            row["reasons"].append(f"due {due}, after this run's horizon ({horizon_end})")
        else:
            row["action"] = "pay_after_check" if v["state"] == "new_ready" else "pay"
            if v["state"] == "new_ready":
                row["reasons"].append("first payment to a newly created vendor: confirm the bank account by penny drop "
                                      "and a call-back to a number from the vendor's own documents")
            if due < run_date:
                row["reasons"].append(f"overdue since {due}")
        if row["msme"] and row["action"] not in ("pay", "pay_after_check") and due and due <= horizon_end:
            msme_alerts.append({"invoice_id": inv["invoice_id"], "vendor": inv["vendor"], "legal_due": due.isoformat(),
                                "days_left": (due - run_date).days, "blocked_by": row["action"],
                                "partial_release_possible": row.get("partial_release_possible", 0)})
        out.append(row)

    order = {"pay": 0, "pay_after_check": 1, "hold_match": 2, "hold_vendor": 3, "block": 4, "schedule": 5}
    out.sort(key=lambda r: (order[r["action"]], r["due_date"] or "9999"))
    totals = {}
    for r in out:
        totals[r["action"]] = round(totals.get(r["action"], 0) + r["total"], 2)
    return {"run_date": run_date.isoformat(), "horizon_end": horizon_end.isoformat(), "totals": totals,
            "vendor_checks": vendors_check["counts"], "match_summary": {k: match["summary"][k] for k in ("approve", "hold")},
            "msme_alerts": sorted(msme_alerts, key=lambda a: a["days_left"]), "invoices": out}


def to_md(res):
    t = res["totals"]
    L = [f"# Payment run proposal, {res['run_date']}", "",
         f"Pay {t.get('pay', 0):,.0f} now, {t.get('pay_after_check', 0):,.0f} after bank checks; "
         f"hold {t.get('hold_match', 0) + t.get('hold_vendor', 0):,.0f}; block {t.get('block', 0):,.0f}; "
         f"schedule {t.get('schedule', 0):,.0f} for later runs.", ""]
    if res["msme_alerts"]:
        L += ["**MSME invoices at or past their legal due date and not in this run:**"]
        L += [f"- {a['invoice_id']} {a['vendor']}: due {a['legal_due']} ({a['days_left']} days), {a['blocked_by']}"
              + (f"; the matched part, {a['partial_release_possible']:,.0f}, can be released now"
                 if a["partial_release_possible"] else "") for a in res["msme_alerts"]]
        L.append("")
    L += ["| Invoice | Vendor | Total | Due | Action | Why |", "|---|---|---|---|---|---|"]
    for r in res["invoices"]:
        L.append(f"| {r['invoice_id']} | {r['vendor']}{' (MSME)' if r['msme'] else ''} | {r['total']:,.0f} | "
                 f"{r['due_date'] or '-'} | {r['action']} | {'; '.join(r['reasons']) or '-'} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--horizon-days", type=int, default=7)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = payment_run(Path(a.data), d(a.run_date), a.horizon_days)
    except (RuntimeError, OSError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
