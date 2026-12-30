#!/usr/bin/env python3
"""Cloud cost review for a FinOps weekly: anomalies, waste, tagging and budget run-rate.

  - Anomalies: each project/service's daily cost against its own trailing
    median (robust z-score on the median absolute deviation), so weekday and
    weekend swings do not trip it. Consecutive anomalous days are grouped
    into one event with its extra spend so far and per day.
  - Waste: idle VMs (low CPU), unattached disks, old snapshots, load
    balancers with no traffic, with monthly savings.
  - Tagging: spend with no team tag, by project.
  - Budget: month-to-date and projected month-end spend per team vs budget,
    using the last 7 days as the run-rate (anomalies included, since they are
    still being paid for).

Standard library only.

Usage:
  cost_review.py daily_costs.csv --as-of 2026-12-28 [--resources resources.csv]
                 [--budgets budgets.csv] [--thresholds thresholds.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import calendar
import csv
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime as _dt
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py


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

DEFAULT_TH = Path(__file__).resolve().parent.parent / "assets" / "thresholds.json"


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
        r = CleanDictReader(f)
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in r]
        missing = [c for c in required if c not in (r.fieldnames or [])]
    if missing:
        raise ValueError(f"{Path(path).name}: missing columns {missing}")
    rows = [x for x in rows if any(x.values())]
    if what and not rows:
        raise ValueError(f"{Path(path).name}: no {what} rows")
    return rows


def anomalies(rows, as_of, th):
    series = defaultdict(dict)
    teams = {}
    for r in rows:
        d = parse_date(r["date"], "cost date")
        if d <= as_of:
            key = (r["project"], r["service"])
            series[key][d] = series[key].get(d, 0.0) + float(r["cost"])
            teams[key] = r.get("team") or "unallocated"
    events = []
    for key, s in sorted(series.items()):
        days = sorted(s)
        flagged = []
        for d in days:
            # baseline: the most recent clean days (already-flagged days excluded, so a long
            # anomaly is not absorbed into its own baseline), looking back at most 2x the window
            bad = {f[0] for f in flagged}
            clean = [x for x in days if d - timedelta(days=2 * th["baseline_days"]) <= x < d and x not in bad]
            hist = [s[x] for x in clean[-th["baseline_days"]:]]
            if len(hist) < 7:
                continue
            med = statistics.median(hist)
            mad = statistics.median(abs(h - med) for h in hist) or (0.01 * med) or 1.0
            z = (s[d] - med) / (1.4826 * mad)
            if s[d] >= med * th["anomaly_min_ratio"] and s[d] - med >= th["anomaly_min_abs"] and z >= th["robust_z"]:
                flagged.append((d, s[d], med))
        # group consecutive days
        group = []
        for item in flagged + [None]:
            if item and (not group or (item[0] - group[-1][0]).days == 1):
                group.append(item)
                continue
            if group:
                extra = sum(c - m for _, c, m in group)
                ongoing = group[-1][0] == as_of
                events.append({
                    "project": key[0], "service": key[1], "team": teams[key],
                    "start": group[0][0].isoformat(), "end": group[-1][0].isoformat(), "days": len(group),
                    "ongoing": ongoing, "baseline_per_day": round(group[0][2], 2),
                    "latest_per_day": round(group[-1][1], 2),
                    "extra_spend": round(extra, 2),
                    "extra_per_day_if_continues": round(group[-1][1] - group[-1][2], 2) if ongoing else 0.0,
                })
            group = [item] if item else []
    events.sort(key=lambda e: (-e["ongoing"], -e["extra_spend"]))
    return events


def waste(resources, th):
    out = []
    for r in resources:
        rid = r.get("resource_id", "?")
        cost = messy.amount(r.get("monthly_cost"), f"{rid} monthly_cost") or 0.0
        t = messy.snake(r.get("type", ""))
        cpu = messy.percent(r.get("avg_cpu_pct_14d"), f"{rid} avg_cpu_pct_14d")  # 2.1 or 2.1%
        reason = None
        if t == "vm" and cpu is not None and cpu < th["idle_cpu_pct"]:
            reason = f"average CPU {cpu:g}% over 14 days"
        elif t == "disk" and messy.yes_no(r.get("attached")) is False:  # no, No, N, false
            reason = "disk not attached to any machine"
        elif t == "snapshot" and int(r.get("age_days") or 0) > th["snapshot_max_age_days"]:
            reason = f"snapshot is {r['age_days']} days old"
        elif t == "load_balancer" and r.get("requests_14d") == "0":
            reason = "no requests in 14 days"
        if reason:
            out.append({"resource_id": r["resource_id"], "project": r.get("project"), "type": t, "reason": reason, "monthly_saving": cost})
    out.sort(key=lambda x: -x["monthly_saving"])
    return out


def budget(rows, budgets, as_of):
    first = as_of.replace(day=1)
    dim = calendar.monthrange(as_of.year, as_of.month)[1]
    mtd, last7 = defaultdict(float), defaultdict(float)
    for r in rows:
        d = parse_date(r["date"], "cost date")
        team = r.get("team") or "unallocated"
        if first <= d <= as_of:
            mtd[team] += float(r["cost"])
            if d > as_of - timedelta(days=7):
                last7[team] += float(r["cost"])
    remaining = dim - as_of.day
    out = []
    spelled = {messy.key(t): t for t in mtd}  # a budget for Payments is the payments team's budget
    b = {spelled.get(messy.key(x["team"]), x["team"].strip()): messy.amount(x["monthly_budget"], f"budget for {x['team']}")
         for x in budgets}
    for team in sorted(set(mtd) | set(b)):
        proj = mtd[team] + last7[team] / 7 * remaining
        bud = b.get(team)
        out.append({"team": team, "mtd": round(mtd[team], 2), "projected_month_end": round(proj, 2), "budget": bud,
                    "projected_vs_budget": round(proj / bud - 1, 3) if bud else None,
                    "status": None if not bud else ("over" if proj > bud else ("at_risk" if proj > 0.95 * bud else "ok"))})
    return out


def tagging(rows, as_of, th):
    first = as_of.replace(day=1)
    total, untagged = 0.0, defaultdict(float)
    for r in rows:
        d = parse_date(r["date"], "cost date")
        if first <= d <= as_of:
            c = float(r["cost"])
            total += c
            if not r.get("team"):
                untagged[r["project"]] += c
    share = sum(untagged.values()) / total if total else 0
    return {"untagged_share": round(share, 3), "warn": share > th["untagged_warn_share"],
            "by_project": {k: round(v, 2) for k, v in sorted(untagged.items(), key=lambda kv: -kv[1])}}


def review(rows, as_of, resources, budgets, th):
    return {"as_of": as_of.isoformat(), "anomalies": anomalies(rows, as_of, th), "waste": waste(resources, th),
            "monthly_waste_total": round(sum(w["monthly_saving"] for w in waste(resources, th)), 2),
            "tagging": tagging(rows, as_of, th), "budgets": budget(rows, budgets, as_of)}


def to_markdown(res, cur):
    L = [f"# Cloud cost review, {res['as_of']}", "", "## Anomalies", "",
         "| Project | Service | Team | From | Days | Baseline/day | Latest/day | Extra so far | Status |", "|---|---|---|---|---|---|---|---|---|"]
    for e in res["anomalies"]:
        L.append(f"| {e['project']} | {e['service']} | {e['team']} | {e['start']} | {e['days']} | {e['baseline_per_day']:,.0f} | "
                 f"{e['latest_per_day']:,.0f} | {e['extra_spend']:,.0f} | {'ongoing' if e['ongoing'] else 'ended ' + e['end']} |")
    L += ["", f"## Waste ({cur} {res['monthly_waste_total']:,.0f}/month)", "", "| Resource | Project | Why | Saving/month |", "|---|---|---|---|"]
    L += [f"| {w['resource_id']} | {w['project']} | {w['reason']} | {w['monthly_saving']:,.0f} |" for w in res["waste"]]
    t = res["tagging"]
    L += ["", f"## Tagging: {t['untagged_share']:.1%} of month-to-date spend has no team", ""]
    L += [f"- {k}: {cur} {v:,.0f}" for k, v in t["by_project"].items()]
    L += ["", "## Budget run-rate", "", "| Team | MTD | Projected month end | Budget | vs budget | Status |", "|---|---|---|---|---|---|"]
    for b in res["budgets"]:
        vs = f"{b['projected_vs_budget']:+.1%}" if b["projected_vs_budget"] is not None else "-"
        budget = f"{b['budget']:,.0f}" if b['budget'] else '-'
        L.append(f"| {b['team']} | {b['mtd']:,.0f} | {b['projected_month_end']:,.0f} | {budget} | {vs} | {b['status'] or '-'} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("costs", type=Path)
    p.add_argument("--as-of", required=True)
    p.add_argument("--resources", type=Path)
    p.add_argument("--budgets", type=Path)
    p.add_argument("--thresholds", type=Path, default=DEFAULT_TH)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        th = json.loads(a.thresholds.read_text())
        costs = read(a.costs, ("date", "project", "service", "cost"), "cost")
        one_currency(costs, a.costs.name)
        res = review(costs, parse_date(a.as_of, "--as-of"),
                     read(a.resources, ("resource_id", "type")) if a.resources else [],
                     read(a.budgets, ("team", "monthly_budget")) if a.budgets else [], th)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, th.get("currency", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
