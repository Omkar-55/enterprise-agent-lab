#!/usr/bin/env python3
"""Sales quarter close: the forecast call and the commission accrual from one CRM export.

Sales ops runs the forecast call and finance books the commission accrual,
usually from two different spreadsheets that disagree. This workflow runs both
from the same CRM export:

1. pipeline-review flags deal hygiene and rolls up the call per rep.
2. The export is mapped to commission lines, and sales-commission-calc prices
   three outcomes: what is booked, booked plus commit, and booked plus commit
   plus best case. The plan's accelerators apply, so commission does not grow
   in step with bookings.
3. This script joins them. For each rep it shows the payout in each outcome, and
   the commission riding on commit deals with high-severity hygiene flags.
   That is the part of the accrual to question before booking it.

Usage:
  run_quarter_close.py [--data DIR] --as-of 2026-12-29 --quarter-start 2026-10-01 --quarter-end 2026-12-31 [--format json|md]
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


def run_skill(skill, script, args, ok=(0, 1)):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in ok or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def commission_lines(deals, close_override=None):
    out = []
    for d in deals:
        out.append({"deal_id": d["deal_id"], "rep": d["owner"], "close_date": close_override or d["close_date"],
                    "type": d.get("type") or "new", "acv": d["amount"], "term_months": d.get("term_months") or "12",
                    "split_pct": d.get("split_pct") or "100", "cancelled_date": ""})
    return out


def payouts(lines, data, plan_path, tmp, name):
    p = Path(tmp) / f"{name}.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["deal_id", "rep", "close_date", "type", "acv", "term_months", "split_pct", "cancelled_date"])
        w.writeheader()
        w.writerows(lines)
    res = run_skill("sales-commission-calc", "commissions.py", [str(p), "--reps", str(data / "reps.csv"), "--plan", str(plan_path)])
    return {r["rep"]: r for r in res["reps"]}, res["exceptions"]


def quarter_close(data, as_of, qs, qe):
    deals = read(data / "crm_deals.csv")
    pipe = run_skill("pipeline-review", "pipeline.py", [str(data / "crm_deals.csv"), "--quotas", str(data / "quotas.csv"),
                                                        "--as-of", as_of, "--quarter-start", qs, "--quarter-end", qe])
    flagged_high = {i["deal_id"]: [f["code"] for f in i["flags"] if f["severity"] == "high"] for i in pipe["deal_issues"]}
    flagged_high = {k: v for k, v in flagged_high.items() if v}
    in_q = [d for d in deals if qs <= d["close_date"] <= qe]
    booked = [d for d in in_q if d["stage"] == "closed_won"]
    commit = [d for d in in_q if d["forecast_category"] == "commit" and d["stage"] != "closed_won"]
    best = [d for d in in_q if d["forecast_category"] == "best_case"]
    clean_commit = [d for d in commit if d["deal_id"] not in flagged_high]
    plan = data / "comp_plan.json"
    with tempfile.TemporaryDirectory() as tmp:
        # deals still open are priced as if they close on the last day of the quarter
        b, ex = payouts(commission_lines(booked), data, plan, tmp, "booked")
        e, _ = payouts(commission_lines(booked) + commission_lines(commit, qe), data, plan, tmp, "expected")
        h, _ = payouts(commission_lines(booked) + commission_lines(commit + best, qe), data, plan, tmp, "high")
        c, _ = payouts(commission_lines(booked) + commission_lines(clean_commit, qe), data, plan, tmp, "clean")
    reps = []
    for r in pipe["reps"]:
        name = r["owner"]
        row = {"rep": name, "quota": r["quota"], "booked": r["closed_won"], "commit": r["commit"],
               "best_case": r["best_case"], "risk_adjusted_call": r["risk_adjusted_call"],
               "payout_booked": b.get(name, {}).get("payout", 0.0),
               "payout_if_commit_closes": e.get(name, {}).get("payout", 0.0),
               "payout_if_best_case_closes": h.get(name, {}).get("payout", 0.0),
               "commission_on_flagged_commit": round(e.get(name, {}).get("payout", 0.0) - c.get(name, {}).get("payout", 0.0), 2),
               "flagged_commit_deals": [{"deal_id": d["deal_id"], "amount": float(d["amount"]), "flags": flagged_high[d["deal_id"]]}
                                        for d in commit if d["owner"] == name and d["deal_id"] in flagged_high],
               "accelerator_reached_if_commit_closes": any(bd["multiplier"] > 1 for bd in e.get(name, {}).get("bands", []))}
        reps.append(row)
    tot = {k: round(sum(r[k] for r in reps), 2) for k in ("payout_booked", "payout_if_commit_closes",
                                                         "payout_if_best_case_closes", "commission_on_flagged_commit")}
    return {"as_of": as_of, "quarter": {"start": qs, "end": qe},
            "team_call": {k: pipe["team"].get(k) for k in ("quota", "closed_won", "commit", "forecast_call", "risk_adjusted_call")},
            "accrual": {"low_booked_only": tot["payout_booked"], "expected_with_commit": tot["payout_if_commit_closes"],
                        "high_with_best_case": tot["payout_if_best_case_closes"],
                        "to_question_flagged_commit": tot["commission_on_flagged_commit"]},
            "reps": reps, "commission_data_exceptions": ex}


def to_md(res):
    a, t = res["accrual"], res["team_call"]
    L = [f"# Sales quarter close, as of {res['as_of']}", "",
         f"Team call {t['forecast_call']:,.0f} (risk-adjusted {t['risk_adjusted_call']:,.0f}) against quota {t['quota']:,.0f}.",
         f"Commission accrual: {a['low_booked_only']:,.0f} booked, {a['expected_with_commit']:,.0f} if commit closes, "
         f"{a['high_with_best_case']:,.0f} if best case also closes. {a['to_question_flagged_commit']:,.0f} of the expected "
         "accrual rides on commit deals with high-severity hygiene flags.", "",
         "| Rep | Booked | Payout now | If commit closes | If best case closes | Rides on flagged commit | Flagged commit deals |",
         "|---|---|---|---|---|---|---|"]
    for r in res["reps"]:
        fl = "; ".join(f"{d['deal_id']} ({', '.join(d['flags'])})" for d in r["flagged_commit_deals"]) or "-"
        acc = " (accelerator)" if r["accelerator_reached_if_commit_closes"] else ""
        L.append(f"| {r['rep']} | {r['booked']:,.0f} | {r['payout_booked']:,.0f} | {r['payout_if_commit_closes']:,.0f}{acc} | "
                 f"{r['payout_if_best_case_closes']:,.0f} | {r['commission_on_flagged_commit']:,.0f} | {fl} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--quarter-start", required=True)
    ap.add_argument("--quarter-end", required=True)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = quarter_close(Path(a.data), a.as_of, a.quarter_start, a.quarter_end)
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
