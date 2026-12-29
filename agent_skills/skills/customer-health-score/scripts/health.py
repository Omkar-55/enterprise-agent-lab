#!/usr/bin/env python3
"""Customer health score and churn-risk list for a B2B customer success team.

Scores each account 0-100 from seven explainable components (seat usage,
usage trend, feature adoption, support pain, NPS, relationship, billing),
assigns green/amber/red, names the biggest drags on each score, and builds the
renewal risk list: red or amber accounts renewing inside the window, ranked by
ARR at risk. Also lists expansion candidates (seats nearly full, healthy).

Standard library only.

Usage:
  health.py accounts.csv --as-of 2026-12-29 [--model health_model.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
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

DEFAULT_MODEL = Path(__file__).resolve().parent.parent / "assets" / "health_model.json"


def f(v, default=None, what="value"):
    v = (v or "").strip()
    if not v:
        return default
    try:
        return float(v)
    except ValueError:
        raise ValueError(f"{what} {v!r} is not a number; write it in full, for example 4800000 rather than 48 lakh") from None


def clamp(x):
    return max(0.0, min(100.0, x))


def components(a):
    c, why = {}, {}
    seats, active, prev = f(a.get("seats_purchased")), f(a.get("seats_active_30d")), f(a.get("seats_active_prev_30d"))
    if seats and active is not None:
        util = active / seats
        c["usage"] = clamp(util / 0.8 * 100)  # 80% of seats active = full marks
        why["usage"] = f"{util:.0%} of {seats:.0f} seats active"
    if active is not None and prev:
        trend = active / prev - 1
        c["usage_trend"] = clamp(70 + trend * 200)  # flat = 70, -35% = 0, +15% = 100
        why["usage_trend"] = f"active seats {trend:+.0%} vs previous 30 days"
    adopt = f(a.get("core_feature_adoption_pct"))
    if adopt is not None:
        c["adoption"] = clamp(adopt / 70 * 100)
        why["adoption"] = f"uses {adopt:.0f}% of core features"
    t90, p1 = f(a.get("tickets_90d")), f(a.get("p1_tickets_90d"), 0)
    if t90 is not None and seats:
        per100 = t90 / seats * 100
        c["support"] = clamp(100 - per100 * 4 - p1 * 15)
        why["support"] = f"{t90:.0f} tickets in 90 days ({p1:.0f} P1)"
    nps = f(a.get("nps"))
    if nps is not None:  # the main contact's last 0-10 answer; detractors (0-6) are pulled down harder
        c["sentiment"] = clamp(nps * 10 if nps >= 7 else nps * 6)
        why["sentiment"] = f"last NPS answer {nps:.0f}/10"
    champ_left = (a.get("champion_left") or "").lower() in ("yes", "y", "true", "1")
    exec_days = f(a.get("days_since_exec_meeting"))
    rel = 100.0
    rel_why = []
    if champ_left:
        rel -= 60
        rel_why.append("champion left")
    if exec_days is not None and exec_days > 120:
        rel -= 30
        rel_why.append(f"no exec meeting for {exec_days:.0f} days")
    c["relationship"] = clamp(rel)
    why["relationship"] = ", ".join(rel_why) or "champion in place, exec contact recent"
    overdue = f(a.get("invoice_days_overdue"), 0)
    c["billing"] = clamp(100 - overdue * 1.5)
    why["billing"] = f"invoice {overdue:.0f} days overdue" if overdue else "invoices current"
    return {k: v for k, v in c.items() if v is not None}, why


def score(accounts, model, as_of):
    w = model["weights"]
    out, warnings = [], []
    for a in accounts:
        seats_ = f(a.get("seats_purchased"))
        for col, label in (("seats_active_30d", "last 30 days"), ("seats_active_prev_30d", "the 30 days before")):
            n = f(a.get(col))
            if seats_ and n is not None and n > seats_:
                warnings.append(f"{a['account_id']}: more active seats ({n:,.0f}) than purchased ({seats_:,.0f}) in {label}; "
                                "check the usage export or a seat count that changed, before trusting the usage score")
        comp, why = components(a)
        tw = sum(w[k] for k in comp)
        total = round(sum(comp[k] * w[k] for k in comp) / tw, 1) if tw else None
        tier = "green" if total >= model["tiers"]["green"] else ("amber" if total >= model["tiers"]["amber"] else "red")
        drags = sorted(comp, key=lambda k: (comp[k] - 100) * w[k])[:3]
        renewal = parse_date(a["renewal_date"], f"{a.get('account_id')} renewal_date") if a.get("renewal_date") else None
        days = (renewal - as_of).days if renewal else None
        seats, active = f(a.get("seats_purchased")), f(a.get("seats_active_30d"))
        out.append({
            "account_id": a["account_id"], "name": a.get("name", ""), "arr": f(a.get("arr"), 0, f"{a['account_id']} arr"), "score": total, "tier": tier,
            "renewal_date": renewal.isoformat() if renewal else None, "days_to_renewal": days,
            "components": {k: round(v) for k, v in comp.items()},
            "top_drags": [f"{k}: {why[k]}" for k in drags if comp[k] < 70],
            "champion_left": (a.get("champion_left") or "").lower() in ("yes", "y", "true", "1"),
            "expansion_signal": bool(seats and active and active / seats >= model["expansion_seat_utilisation"] and tier == "green"),
            "missing_data": [k for k in w if k not in comp],
        })
    out.sort(key=lambda x: x["score"])
    window = model["renewal_window_days"]
    # in the renewal window: any amber or red account, and green accounts whose champion left
    risk = [x for x in out if x["days_to_renewal"] is not None and 0 <= x["days_to_renewal"] <= window
            and (x["tier"] != "green" or x["champion_left"])]
    risk.sort(key=lambda x: ({"red": 0, "amber": 1, "green": 2}[x["tier"]], -x["arr"]))
    tiers = {t: {"accounts": sum(x["tier"] == t for x in out), "arr": sum(x["arr"] for x in out if x["tier"] == t)} for t in ("green", "amber", "red")}
    return {"as_of": as_of.isoformat(), "tiers": tiers,
            "arr_at_risk_in_window": sum(x["arr"] for x in risk),
            "renewal_risk": [x["account_id"] for x in risk],
            "expansion_candidates": [x["account_id"] for x in out if x["expansion_signal"]],
            "accounts": out, **({"data_warnings": warnings} if warnings else {})}


def to_markdown(res):
    t = res["tiers"]
    L = [f"# Customer health, {res['as_of']}", "",
         f"**Green:** {t['green']['accounts']} ({t['green']['arr']:,.0f})  **Amber:** {t['amber']['accounts']} ({t['amber']['arr']:,.0f})  "
         f"**Red:** {t['red']['accounts']} ({t['red']['arr']:,.0f})", "",
         f"**ARR at risk renewing in the window:** {res['arr_at_risk_in_window']:,.0f} ({', '.join(res['renewal_risk']) or 'none'})",
         f"**Expansion candidates:** {', '.join(res['expansion_candidates']) or 'none'}", "",
         "| Account | ARR | Score | Tier | Renews in | Biggest drags |", "|---|---|---|---|---|---|"]
    for a in res["accounts"]:
        L.append(f"| {a['account_id']} {a['name']} | {a['arr']:,.0f} | {a['score']} | {a['tier']} | "
                 f"{str(a['days_to_renewal']) + ' d' if a['days_to_renewal'] is not None else '-'} | {'; '.join(a['top_drags']) or '-'} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("accounts", type=Path)
    p.add_argument("--as-of", required=True)
    p.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        with open(a.accounts, newline="", encoding="utf-8-sig") as fh:
            reader = CleanDictReader(fh)
            rows = [r for r in reader if any((v or "").strip() for v in r.values() if isinstance(v, str))]
            cols = reader.fieldnames or []
        missing = [c for c in ("account_id", "arr") if c not in cols]
        if missing:
            raise ValueError(f"{a.accounts.name}: missing columns {missing}")
        if not rows:
            raise ValueError(f"{a.accounts.name}: no account rows")
        cur = sorted({(r.get("currency") or "").upper() for r in rows} - {""})
        if len(cur) > 1:
            raise ValueError(f"{a.accounts.name}: ARR is in several currencies ({', '.join(cur)}); convert to one "
                             "currency first, so ARR at risk is not a mix")
        res = score(rows, json.loads(a.model.read_text()), parse_date(a.as_of, "--as-of"))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
