#!/usr/bin/env python3
"""Financial ratio review from multi-year statements.

Reads a CSV of line items by year (rows = items, columns = years), derives
EBITDA, EBIT, PBT and PAT where they are not given, computes growth,
profitability, returns, liquidity, leverage, coverage and working-capital
ratios for every year, rates the latest year against sector bands
(green / amber / red) and flags adverse trends year on year.

Standard library only.

Usage:
  ratios.py financials.csv [--sector manufacturing|retail|saas|default]
            [--bands sector_bands.json] [--format json|md]

Line item keys (first column) are listed in references/line_items.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

DEFAULT_BANDS = Path(__file__).resolve().parent.parent / "assets" / "sector_bands.json"
REQUIRED = ["revenue", "cogs", "operating_expenses", "depreciation", "interest_expense",
            "cash", "receivables", "inventory", "current_assets", "current_liabilities",
            "payables", "total_debt", "total_equity"]
PCT = {"revenue_growth", "gross_margin", "ebitda_margin", "pat_margin", "roe", "roce", "cfo_to_ebitda"}
DAYS = {"dso_days", "dio_days", "dpo_days", "cash_conversion_cycle_days"}
TRENDS = [  # (ratio, adverse direction, threshold, message)
    ("ebitda_margin", -1, 0.02, "EBITDA margin fell {d:.1f} points"),
    ("gross_margin", -1, 0.02, "Gross margin fell {d:.1f} points"),
    ("dso_days", +1, 15, "Customers are paying {d:.0f} days slower (DSO)"),
    ("dio_days", +1, 15, "Inventory is sitting {d:.0f} days longer (DIO)"),
    ("debt_to_equity", +1, 0.3, "Debt to equity rose by {d:.2f}"),
    ("interest_coverage", -1, 1.0, "Interest coverage fell by {d:.1f}x"),
    ("cfo_to_ebitda", -1, 0.2, "Cash conversion (CFO/EBITDA) fell {d:.1f} points"),
]


class InputError(ValueError):
    pass


def read_financials(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if len(rows) < 2 or len(rows[0]) < 2:
        raise InputError("Expected a header row: item, <year1>, <year2>, ...")
    years = [y.strip() for y in rows[0][1:] if y.strip()]
    data = {y: {} for y in years}
    for r in rows[1:]:
        if not r or not r[0].strip() or r[0].strip().startswith("#"):
            continue
        key = messy.snake(r[0])
        for y, v in zip(years, r[1:]):
            try:  # 25,600, ₹ 25,600 and (1,200) read; a dash or n/a stops rather than becoming zero
                v = messy.amount(v, f"{key} for {y}")
            except ValueError as e:
                raise InputError(f"{e}; write 0 if it is nil") from None
            if v is not None:
                data[y][key] = v
    for y in years:
        missing = [k for k in REQUIRED if k not in data[y]]
        if missing:
            raise InputError(f"{y}: missing line items {missing} (see references/line_items.md)")
    return years, data


def _div(a, b):
    return None if b in (0, None) or a is None else a / b


def compute(years, data):
    out = {}
    prev = None
    for y in years:
        d = data[y]
        rev, cogs = d["revenue"], d["cogs"]
        ebitda = d.get("ebitda", rev - cogs - d["operating_expenses"] + d.get("other_income", 0.0))
        ebit = ebitda - d["depreciation"]
        pbt = d.get("pbt", ebit - d["interest_expense"])
        pat = d.get("pat", pbt - d.get("tax", 0.0))
        debt, eq = d["total_debt"], d["total_equity"]
        cfo, capex = d.get("cfo"), d.get("capex")
        principal = d.get("principal_repayment")
        r = {
            "revenue": rev, "ebitda": round(ebitda, 2), "pat": round(pat, 2),
            "revenue_growth": _div(rev - prev["revenue"], prev["revenue"]) if prev else None,
            "gross_margin": _div(rev - cogs, rev),
            "ebitda_margin": _div(ebitda, rev),
            "pat_margin": _div(pat, rev),
            "roe": _div(pat, eq),
            "roce": _div(ebit, eq + debt),
            "current_ratio": _div(d["current_assets"], d["current_liabilities"]),
            "quick_ratio": _div(d["current_assets"] - d["inventory"], d["current_liabilities"]),
            "debt_to_equity": _div(debt, eq),
            "net_debt_to_ebitda": _div(debt - d["cash"], ebitda) if ebitda > 0 else None,
            "interest_coverage": _div(ebit, d["interest_expense"]),
            "dscr": _div(ebitda, d["interest_expense"] + principal) if principal is not None else None,
            "dso_days": _div(d["receivables"] * 365, rev),
            "dio_days": _div(d["inventory"] * 365, cogs),
            "dpo_days": _div(d["payables"] * 365, cogs),
            "free_cash_flow": round(cfo - capex, 2) if cfo is not None and capex is not None else None,
            "cfo_to_ebitda": _div(cfo, ebitda) if cfo is not None and ebitda > 0 else None,
        }
        if None not in (r["dso_days"], r["dio_days"], r["dpo_days"]):
            r["cash_conversion_cycle_days"] = r["dso_days"] + r["dio_days"] - r["dpo_days"]
        else:
            r["cash_conversion_cycle_days"] = None
        out[y] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
        prev = d
    return out


def bands_for(sector, all_bands):
    b = dict(all_bands["default"])
    if sector != "default":
        if sector not in all_bands:
            raise InputError(f"unknown sector {sector!r}; choose from {[k for k in all_bands if not k.startswith('_')]}")
        b.update(all_bands[sector])
    return b


def rate(value, band):
    if value is None:
        return "n/a"
    good, watch, higher = band["good"], band["watch"], band["higher"]
    if higher:
        return "green" if value >= good else ("amber" if value >= watch else "red")
    return "green" if value <= good else ("amber" if value <= watch else "red")


def review(years, ratios, bands):
    latest = years[-1]
    ratings = {k: rate(ratios[latest].get(k), band) for k, band in bands.items() if not k.startswith("_")}
    trends = []
    for a, b in zip(years, years[1:]):
        for key, direction, thr, msg in TRENDS:
            va, vb = ratios[a].get(key), ratios[b].get(key)
            if va is None or vb is None:
                continue
            change = (vb - va) * direction
            if change >= thr:
                scale = 100 if key in PCT else 1
                trends.append({"from": a, "to": b, "ratio": key, "change": round(vb - va, 4),
                               "message": msg.format(d=abs(vb - va) * scale) + f" ({a} to {b})."})
    reds = sorted(k for k, v in ratings.items() if v == "red")
    ambers = sorted(k for k, v in ratings.items() if v == "amber")
    if len(reds) >= 3 or ("interest_coverage" in reds and "net_debt_to_ebitda" in reds):
        overall = "weak"
    elif reds or len(ambers) >= 3:
        overall = "watch"
    else:
        overall = "sound"
    return {"latest_year": latest, "ratings": ratings, "red": reds, "amber": ambers, "trends": trends, "overall": overall}


def fmt(k, v):
    if v is None:
        return "n/a"
    if k in PCT:
        return f"{v:.1%}"
    if k in DAYS:
        return f"{v:.0f}"
    if k in ("revenue", "ebitda", "pat", "free_cash_flow"):
        return f"{v:,.0f}"
    return f"{v:.2f}"


def to_markdown(res):
    years, R, rv = res["years"], res["ratios"], res["review"]
    keys = ["revenue", "revenue_growth", "gross_margin", "ebitda_margin", "pat_margin", "roe", "roce",
            "current_ratio", "quick_ratio", "debt_to_equity", "net_debt_to_ebitda", "interest_coverage", "dscr",
            "dso_days", "dio_days", "dpo_days", "cash_conversion_cycle_days", "free_cash_flow", "cfo_to_ebitda"]
    L = [f"# Financial ratio review ({res['sector']} bands)", "",
         f"**Overall ({rv['latest_year']}):** {rv['overall']}  **Red:** {', '.join(rv['red']) or 'none'}  **Amber:** {', '.join(rv['amber']) or 'none'}", "",
         "| Ratio | " + " | ".join(years) + f" | {rv['latest_year']} rating |", "|---" * (len(years) + 2) + "|"]
    for k in keys:
        L.append(f"| {k} | " + " | ".join(fmt(k, R[y].get(k)) for y in years) + f" | {rv['ratings'].get(k, '')} |")
    L += ["", "## Adverse trends", ""] + ([f"- {t['message']}" for t in rv["trends"]] or ["- none"])
    L += ["", "_Screening aid. Ratios use closing balances; check one-offs and accounting changes before concluding._", ""]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("financials", type=Path)
    p.add_argument("--sector", default="default")
    p.add_argument("--bands", type=Path, default=DEFAULT_BANDS)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        years, data = read_financials(a.financials)
        ratios = compute(years, data)
        res = {"sector": a.sector, "years": years, "ratios": ratios,
               "review": review(years, ratios, bands_for(a.sector, json.loads(a.bands.read_text())))}
    except (InputError, FileNotFoundError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
