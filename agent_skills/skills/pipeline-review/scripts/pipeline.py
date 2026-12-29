#!/usr/bin/env python3
"""Sales pipeline review for the weekly forecast call.

Flags deal-level hygiene problems (close date in the past, no next step, no
recent activity, stuck in stage, committed too early, close date pushed
repeatedly, zero amount) and rolls the quarter up per rep and for the team:
closed won, commit, best case, weighted pipeline, gap to quota, pipeline
coverage, and a risk-adjusted commit that removes flagged deals.

Standard library only.

Usage:
  pipeline.py deals.csv --quotas quotas.csv --as-of 2026-12-29
              --quarter-start 2026-10-01 --quarter-end 2026-12-31
              [--stages stages.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime as _dt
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

DEFAULT_STAGES = Path(__file__).resolve().parent.parent / "assets" / "stages.json"
REQUIRED = ["deal_id", "account", "owner", "stage", "amount", "close_date", "forecast_category"]


class InputError(ValueError):
    pass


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

PLACEHOLDERS = {"n/a", "na", "-", "--", "none", "nil", "tbd", "tba", "?", "."}


def read(path, required=(), what=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in r]
        missing = [c for c in required if c not in (r.fieldnames or [])]
    if missing:
        raise InputError(f"{Path(path).name}: missing columns {missing}")
    rows = [x for x in rows if any(x.values())]
    for x in rows:
        # CRMs write Closed Won, closed-won and Commit; the stage file and rules use closed_won and commit
        for col in ("stage", "forecast_category"):
            if col in x:
                x[col] = re.sub(r"[^a-z0-9]+", "_", x[col].lower()).strip("_")
        if "next_step" in x and x["next_step"].strip().lower() in PLACEHOLDERS:
            x["next_step"] = ""  # N/A, TBD and a dash say there is no next step
        if "amount" in x and x["amount"]:
            try:
                float(x["amount"])
            except ValueError:
                raise InputError(f"{x.get('deal_id', '?')}: amount {x['amount']!r} is not a number; write it in full, "
                                 "for example 1800000 rather than 1.8M or 18 lakh") from None
    if what and not rows:
        raise InputError(f"{Path(path).name}: no {what} rows")
    return rows


def d(s):
    return parse_date(s) if s else None


def review(deals, quotas, cfg, as_of, q_start, q_end):
    stages = cfg["stages"]
    commit_order = stages[cfg["commit_min_stage"]]["order"]
    open_amounts = [float(x["amount"] or 0) for x in deals if x["stage"] not in ("closed_won", "closed_lost") and float(x["amount"] or 0) > 0]
    median_amt = statistics.median(open_amounts) if open_amounts else 0
    issues = []
    reps = defaultdict(lambda: {"closed_won": 0.0, "commit": 0.0, "best_case": 0.0, "pipeline": 0.0, "weighted": 0.0,
                                "flagged_commit": 0.0, "open_deals": 0, "flagged_deals": 0})
    for x in deals:
        if x["stage"] not in stages:
            raise InputError(f"{x['deal_id']}: unknown stage {x['stage']!r}; known: {sorted(stages)}")
        st = stages[x["stage"]]
        amt = float(x["amount"] or 0)
        close = d(x["close_date"])
        in_q = close is not None and q_start <= close <= q_end
        r = reps[x["owner"]]
        if x["stage"] == "closed_won":
            if in_q:
                r["closed_won"] += amt
            continue
        if x["stage"] == "closed_lost":
            continue
        flags = []

        def flag(code, msg, sev="medium"):
            flags.append({"code": code, "severity": sev, "detail": msg})

        if close and close < as_of:
            flag("CLOSE_DATE_PASSED", f"close date {close.isoformat()} has passed but the deal is open", "high")
        if not x.get("next_step"):
            flag("NO_NEXT_STEP", "no next step recorded")
        last = d(x.get("last_activity_date"))
        if last and (as_of - last).days > cfg["stale_activity_days"]:
            flag("STALE", f"no activity for {(as_of - last).days} days", "high" if x["forecast_category"] == "commit" else "medium")
        entered = d(x.get("stage_entered_date"))
        if entered and st.get("max_days") and (as_of - entered).days > st["max_days"]:
            flag("STUCK_IN_STAGE", f"{(as_of - entered).days} days in {x['stage']} (benchmark {st['max_days']})")
        if x["forecast_category"] == "commit" and st["order"] < commit_order:
            flag("EARLY_COMMIT", f"in commit at {x['stage']}; commit needs {cfg['commit_min_stage']} or later", "high")
        pushes = int(x.get("close_date_changes") or 0)
        if pushes >= 2:
            flag("PUSHED", f"close date moved {pushes} times", "high" if pushes >= 3 else "medium")
        if amt <= 0:
            flag("NO_AMOUNT", "amount is zero or missing")
        if median_amt and amt > cfg["big_deal_multiple_of_median"] * median_amt and in_q:
            flag("BIG_DEAL", f"{amt / median_amt:.1f}x the median open deal; inspect before calling it", "low")
        if in_q:
            r["open_deals"] += 1
            cat = x["forecast_category"]
            if cat in ("commit", "best_case", "pipeline"):
                r[cat] += amt
            r["weighted"] += amt * st["probability"]
            if flags and any(f["severity"] == "high" for f in flags):
                r["flagged_deals"] += 1
                if cat == "commit":
                    r["flagged_commit"] += amt
        if flags:
            issues.append({"deal_id": x["deal_id"], "account": x["account"], "owner": x["owner"], "stage": x["stage"],
                           "amount": amt, "forecast_category": x["forecast_category"], "in_quarter": in_q, "flags": flags})
    q = {row["owner"]: float(row["quota"]) for row in quotas}
    rows = []
    for owner in sorted(set(reps) | set(q)):
        r = reps[owner]
        quota = q.get(owner, 0.0)
        gap = max(0.0, quota - r["closed_won"])
        open_q = r["commit"] + r["best_case"] + r["pipeline"]
        rows.append({
            "owner": owner, "quota": quota, "closed_won": r["closed_won"], "commit": r["commit"], "best_case": r["best_case"],
            "pipeline": r["pipeline"], "weighted": round(r["weighted"], 2),
            "forecast_call": r["closed_won"] + r["commit"],
            "risk_adjusted_call": r["closed_won"] + r["commit"] - r["flagged_commit"],
            "attainment_if_commit_lands": round((r["closed_won"] + r["commit"]) / quota, 3) if quota else None,
            "gap_to_quota": gap,
            "coverage": round(open_q / gap, 2) if gap else None,
            "flagged_deals": r["flagged_deals"],
        })
    tot = {k: sum(r[k] for r in rows) for k in ("quota", "closed_won", "commit", "best_case", "pipeline", "weighted", "forecast_call", "risk_adjusted_call", "gap_to_quota")}
    open_total = tot["commit"] + tot["best_case"] + tot["pipeline"]
    tot["coverage"] = round(open_total / tot["gap_to_quota"], 2) if tot["gap_to_quota"] else None
    tot["attainment_if_commit_lands"] = round(tot["forecast_call"] / tot["quota"], 3) if tot["quota"] else None
    tot["attainment_risk_adjusted"] = round(tot["risk_adjusted_call"] / tot["quota"], 3) if tot["quota"] else None
    sev = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: (not i["in_quarter"], min(sev[f["severity"]] for f in i["flags"]), -i["amount"]))
    return {"as_of": as_of.isoformat(), "quarter": [q_start.isoformat(), q_end.isoformat()], "team": tot, "reps": rows, "deal_issues": issues}


def money(x):
    return f"{x / 100000:,.1f}L"


def to_markdown(res):
    t = res["team"]
    L = [f"# Pipeline review, {res['as_of']} (quarter {res['quarter'][0]} to {res['quarter'][1]})", "",
         f"**Team:** quota {money(t['quota'])}, won {money(t['closed_won'])}, call {money(t['forecast_call'])} "
         f"({t['attainment_if_commit_lands']:.0%}), risk-adjusted {money(t['risk_adjusted_call'])} ({t['attainment_risk_adjusted']:.0%}), "
         f"coverage {t['coverage']}x of the remaining gap", "",
         "| Rep | Quota | Won | Commit | Best case | Call | Risk-adj. call | Coverage | Flagged deals |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["reps"]:
        L.append(f"| {r['owner']} | {money(r['quota'])} | {money(r['closed_won'])} | {money(r['commit'])} | {money(r['best_case'])} | "
                 f"{money(r['forecast_call'])} | {money(r['risk_adjusted_call'])} | {r['coverage'] if r['coverage'] is not None else '-'}x | {r['flagged_deals']} |")
    L += ["", "## Deals to inspect", "", "| Deal | Account | Owner | Stage | Amount | Category | Flags |", "|---|---|---|---|---|---|---|"]
    for i in res["deal_issues"]:
        fl = "; ".join(f"{f['code']}: {f['detail']}" for f in i["flags"])
        L.append(f"| {i['deal_id']} | {i['account']} | {i['owner']} | {i['stage']} | {money(i['amount'])} | {i['forecast_category']} | {fl} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("deals", type=Path)
    p.add_argument("--quotas", type=Path, required=True)
    p.add_argument("--as-of", required=True)
    p.add_argument("--quarter-start", required=True)
    p.add_argument("--quarter-end", required=True)
    p.add_argument("--stages", type=Path, default=DEFAULT_STAGES)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        deals = read(a.deals, REQUIRED, "deal")
        one_currency(deals, a.deals.name)
        res = review(deals, read(a.quotas, ("owner",)), json.loads(a.stages.read_text()), parse_date(a.as_of, "--as-of"),
                     parse_date(a.quarter_start, "--quarter-start"), parse_date(a.quarter_end, "--quarter-end"))
    except (InputError, FileNotFoundError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
