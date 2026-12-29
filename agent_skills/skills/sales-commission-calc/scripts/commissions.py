#!/usr/bin/env python3
"""Calculate sales commissions for one plan period, with a statement per rep.

Credits each rep with their split of each deal, prorates quota for reps who
started during the period, pays new business through marginal accelerator
tiers, adds the renewal rate and the multi-year kicker, applies the cap,
claws back commission on deals cancelled within the clawback window, recovers
draws, and lists the exceptions that must be fixed before payroll (splits that
don't add up to 100%, unknown reps, duplicate deal lines, deals outside the
period).

Usage:
  commissions.py deals.csv --reps reps.csv [--plan assets/comp_plan.json] [--format json|md]

deals.csv: deal_id, rep, close_date, type (new|expansion|renewal), acv, term_months, split_pct, cancelled_date
reps.csv:  rep, role, quarterly_quota, start_date, draw_paid
Exit code 1 when there are exceptions to fix before paying.
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime as _dt
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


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
            return _dt.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{what} {s!r} is not a date this script reads; use YYYY-MM-DD or DD/MM/YYYY")


def one_currency(rows, name):
    cur = sorted({(r.get("currency") or "").strip().upper() for r in rows} - {""})
    if len(cur) > 1:
        raise ValueError(f"{name}: amounts are in several currencies ({', '.join(cur)}); "
                         "run one currency at a time or convert first, so totals are not mixed")

def read(path, required=(), what=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in next(r, [])]
        rows = [dict(zip(header, [c.strip() for c in row])) for row in r if any(c.strip() for c in row)]
    missing = [c for c in required if c not in header]
    if missing:
        raise ValueError(f"{Path(path).name}: missing columns {missing}")
    if what and not rows:
        raise ValueError(f"{Path(path).name}: no {what} rows")
    return rows


def num(s):
    """Amounts and percentages as exports write them: Rs. 10,00,000, a rupee sign, 50%."""
    t = re.sub(r"^(?:rs\.?|inr|\u20b9|\$)\s*", "", (s or "").strip(), flags=re.I).replace(",", "").rstrip("%").strip()
    if not t:
        return 0.0
    try:
        return float(t)
    except ValueError:
        raise ValueError(f"{s!r} is not a number") from None


def d(s):
    return parse_date(s) if s and s.strip() else None


def tiered(credit, quota, rate, tiers):
    """Marginal payout: each band of attainment is paid at rate x its multiplier."""
    lines, total = [], 0.0
    for t in tiers:
        lo = t["from"] * quota
        hi = credit if t["to"] is None else min(credit, t["to"] * quota)
        if hi <= lo:
            continue
        pay = (hi - lo) * rate * t["multiplier"]
        lines.append({"band": f"{int(t['from'] * 100)}-{'' if t['to'] is None else int(t['to'] * 100)}%",
                      "credit": round(hi - lo, 2), "multiplier": t["multiplier"], "commission": round(pay, 2)})
        total += pay
    return total, lines


def calculate(deals, reps, plan):
    ps, pe = d(plan["period"]["start"]), d(plan["period"]["end"])
    days = (pe - ps).days + 1
    claw_days = plan.get("clawback_days", 90)
    rep_info = {r["rep"]: r for r in reps}
    by_fold = {r["rep"].strip().casefold(): r["rep"] for r in reps}
    for x in deals:  # isha kapoor and Isha Kapoor are the same rep
        x["rep"] = by_fold.get(x["rep"].strip().casefold(), x["rep"].strip())
    exceptions = []

    split_sum, seen = {}, set()
    for x in deals:
        key = (x["deal_id"], x["rep"])
        if key in seen:
            exceptions.append({"deal_id": x["deal_id"], "issue": f"duplicate line for {x['rep']}; counted once"})
            continue  # a duplicate is counted once, so it does not add to the split either
        seen.add(key)
        split_sum[x["deal_id"]] = split_sum.get(x["deal_id"], 0.0) + num(x.get("split_pct") or 100)
    for deal_id, total in split_sum.items():
        if abs(total - 100) > 0.01:
            exceptions.append({"deal_id": deal_id, "issue": f"splits add up to {total:g}%, not 100%; credited as recorded"})

    stmt = {r: {"lines": [], "new_credit": 0.0, "renewal_credit": 0.0, "kicker": 0.0, "renewal_commission": 0.0,
                "clawback": 0.0} for r in rep_info}
    counted = set()
    for x in deals:
        rep, cd, cancel = x["rep"], d(x["close_date"]), d(x.get("cancelled_date"))
        if (x["deal_id"], rep) in counted:
            continue
        counted.add((x["deal_id"], rep))
        if rep not in rep_info:
            exceptions.append({"deal_id": x["deal_id"], "issue": f"rep {rep!r} is not on the rep list; not credited"})
            continue
        role = plan["roles"].get(rep_info[rep]["role"])
        if role is None:
            exceptions.append({"deal_id": x["deal_id"], "issue": f"no plan for role {rep_info[rep]['role']!r}"})
            continue
        share = num(x.get("split_pct") or 100) / 100
        credit = num(x["acv"]) * share
        kind = (x.get("type") or "new").strip().lower()
        if kind not in ("new", "expansion", "renewal"):
            exceptions.append({"deal_id": x["deal_id"], "issue": f"deal type {kind!r} is not in the plan (new, expansion, renewal); "
                                                                  "not credited until someone says which it is"})
            continue
        s = stmt[rep]
        if cd and cd < ps and cancel and ps <= cancel <= pe and (cancel - cd).days <= claw_days:
            amt = credit * role["rate_new" if kind != "renewal" else "rate_renewal"]
            s["clawback"] += amt
            s["lines"].append({"deal_id": x["deal_id"], "status": "clawback",
                               "note": f"closed {cd}, cancelled {cancel} ({(cancel - cd).days} days); recovers base-rate commission",
                               "amount": round(-amt, 2)})
            continue
        if not cd or cd < ps or cd > pe:
            if not cd:
                exceptions.append({"deal_id": x["deal_id"], "issue": "no close date; not credited until it has one"})
            elif cd > pe:
                exceptions.append({"deal_id": x["deal_id"], "issue": f"closes {cd}, after the period; belongs to the next statement"})
            elif cancel and ps <= cancel <= pe:
                s["lines"].append({"deal_id": x["deal_id"], "status": "no clawback",
                                   "note": f"closed {cd}, cancelled {cancel} ({(cancel - cd).days} days), after the {claw_days}-day window",
                                   "amount": 0.0})
            elif not cancel:  # a deal from an earlier period on this statement: paid already, or missed then
                exceptions.append({"deal_id": x["deal_id"], "issue": f"closed {cd}, before the period; not credited here, "
                                                                      "so check it was paid on an earlier statement"})
            continue
        if cancel and cancel <= pe:
            s["lines"].append({"deal_id": x["deal_id"], "status": "excluded", "note": f"cancelled {cancel}", "amount": 0.0})
            continue
        line = {"deal_id": x["deal_id"], "type": kind, "acv": num(x["acv"]), "split_pct": round(share * 100, 2),
                "credit": round(credit, 2), "status": "credited"}
        if kind == "renewal":
            s["renewal_credit"] += credit
            pay = credit * role["rate_renewal"]
            s["renewal_commission"] += pay
            line["amount"] = round(pay, 2)
        else:
            s["new_credit"] += credit
            my = role.get("multi_year")
            if my and num(x.get("term_months")) >= my["min_term_months"]:
                k = credit * my["extra_rate"]
                s["kicker"] += k
                line["multi_year_kicker"] = round(k, 2)
        s["lines"].append(line)

    out = []
    for rep, s in stmt.items():
        info = rep_info[rep]
        role = plan["roles"].get(info["role"])
        if role is None:
            continue
        quota = num(info["quarterly_quota"])
        start = d(info.get("start_date"))
        prorate = 1.0
        if start and start > ps:
            prorate = max(0, (pe - start).days + 1) / days
        q = quota * prorate
        new_comm, bands = tiered(s["new_credit"], q, role["rate_new"], role["tiers"]) if q else (0.0, [])
        target = q * role["rate_new"]
        cap = role.get("cap_multiple_of_target")
        capped = cap is not None and new_comm > cap * target
        if capped:
            new_comm = cap * target
        gross = new_comm + s["kicker"] + s["renewal_commission"] - s["clawback"]
        draw = num(info.get("draw_paid"))
        net = gross - draw
        out.append({
            "rep": rep, "role": info["role"], "quota": round(q, 2), "quota_prorated": prorate < 1,
            "new_credit": round(s["new_credit"], 2), "attainment_pct": round(100 * s["new_credit"] / q, 1) if q else None,
            "new_commission": round(new_comm, 2), "bands": bands, "capped": capped,
            "multi_year_kicker": round(s["kicker"], 2), "renewal_credit": round(s["renewal_credit"], 2),
            "renewal_commission": round(s["renewal_commission"], 2), "clawback": round(-s["clawback"], 2) + 0.0,
            "gross": round(gross, 2), "draw_recovered": round(min(draw, max(gross, 0)), 2),
            "payout": round(max(net, 0), 2), "carry_forward_negative": round(min(net, 0), 2),
            "lines": s["lines"],
        })
    out.sort(key=lambda r: -r["payout"])
    return {"period": plan["period"], "currency": plan.get("currency", ""),
            "total_payout": round(sum(r["payout"] for r in out), 2), "reps": out, "exceptions": exceptions}


def to_md(res):
    c = res["currency"]
    L = [f"# Commissions {res['period']['start']} to {res['period']['end']}", "",
         f"Total payout {c} {res['total_payout']:,.0f}.", "",
         "| Rep | Quota | Attainment | New | Kicker | Renewal | Clawback | Draw | Payout |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["reps"]:
        L.append(f"| {r['rep']}{' (prorated)' if r['quota_prorated'] else ''} | {r['quota']:,.0f} | {r['attainment_pct']}% | "
                 f"{r['new_commission']:,.0f}{' capped' if r['capped'] else ''} | {r['multi_year_kicker']:,.0f} | "
                 f"{r['renewal_commission']:,.0f} | {r['clawback']:,.0f} | {r['draw_recovered']:,.0f} | {r['payout']:,.0f} |")
    if res["exceptions"]:
        L += ["", "## Fix before payroll", ""] + [f"- {e['deal_id']}: {e['issue']}" for e in res["exceptions"]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deals")
    ap.add_argument("--reps", required=True)
    ap.add_argument("--plan", default=str(HERE / "assets" / "comp_plan.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        deals = read(a.deals, ("deal_id", "rep", "close_date", "acv"), "deal")
        one_currency(deals, Path(a.deals).name)
        res = calculate(deals, read(a.reps, ("rep", "role", "quarterly_quota"), "rep"), json.loads(Path(a.plan).read_text()))
    except (OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 1 if res["exceptions"] else 0


if __name__ == "__main__":
    sys.exit(main())
