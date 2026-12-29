#!/usr/bin/env python3
"""Backtest demand forecasts against actuals, per item and for the portfolio.

Metrics: WAPE, MAPE (zero-actual periods left out and counted), bias, tracking
signal, forecast value added (FVA) against a naive forecast (last period's
actual), error drift between the first and last third of the window, and the
Syntetos-Boylan demand class (smooth, intermittent, erratic, lumpy). With unit
costs it ranks items by the value of their error, which is where planners
should look first.

Usage:
  backtest.py actuals.csv forecasts.csv [--items skus.csv] [--policy p.json] [--format json|md]

actuals.csv: period, item, actual          (all history; earlier periods feed the naive forecast)
forecasts.csv: period, item, forecast      (the periods being backtested)
items.csv: item, description, unit_cost    (optional)
Column names may also be week/date/month for period and sku/product for item.
Periods must sort as text (ISO dates like 2026-10-05, or 2026-W41, 2026-10).
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

HERE = Path(__file__).resolve().parent.parent
PERIOD_COLS = ("period", "week", "date", "month")
ITEM_COLS = ("item", "sku", "product", "item_id")


class InputError(Exception):
    pass


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in next(r, [])]
        return header, [dict(zip(header, [c.strip() for c in row])) for row in r if any(c.strip() for c in row)]


def pick(header, options, what, path):
    for o in options:
        if o in header:
            return o
    raise InputError(f"{path}: no {what} column (looked for {', '.join(options)}); found {header}")


def num(s, where):
    try:  # 1,021 and ₹180 read; n/a, - and text stop the run instead of counting as zero demand
        v = messy.amount(s, where)
    except ValueError as e:
        raise InputError(f"{e}; leave the cell blank if there is no figure for that period") from None
    if v is None:
        raise InputError(f"{where}: blank")
    return v


def period(s):
    """A week or day written 2026-10-05 or 05/10/2026 is the same period; month labels like 2026-10 stay as written."""
    try:
        return messy.parse_date(s).isoformat()
    except ValueError:
        return s.strip()


def load_series(path, value_cols):
    header, rows = read_rows(path)
    pc, ic = pick(header, PERIOD_COLS, "period", path), pick(header, ITEM_COLS, "item", path)
    vc = pick(header, value_cols, value_cols[0], path)
    out = {}
    for i, r in enumerate(rows, start=2):
        if not r.get(vc):
            continue
        key = (messy.code(r[ic]), period(r[pc]))  # sku-a is SKU-A
        out[key] = out.get(key, 0.0) + num(r[vc], f"{path} line {i}")
    return out


def demand_class(history, pol):
    nz = [a for a in history if a > 0]
    if not nz:
        return "no demand", None, None
    adi = len(history) / len(nz)
    mean = sum(nz) / len(nz)
    cv2 = (sum((x - mean) ** 2 for x in nz) / len(nz)) / mean ** 2 if len(nz) > 1 else 0.0
    hi_adi, hi_cv = adi >= pol["adi_cutoff"], cv2 >= pol["cv2_cutoff"]
    cls = {(False, False): "smooth", (True, False): "intermittent", (False, True): "erratic", (True, True): "lumpy"}[(hi_adi, hi_cv)]
    return cls, round(adi, 2), round(cv2, 2)


def pct(x):
    return None if x is None else round(100 * x, 1)


def backtest(actuals, forecasts, pol, unit_cost=None, names=None):
    unit_cost = unit_cost or {}
    items = sorted({i for i, _ in forecasts})
    hist = {}
    for (i, p), a in actuals.items():
        hist.setdefault(i, {})[p] = a
    rows, tot = [], {"a": 0.0, "f": 0.0, "abs": 0.0, "naive_abs": 0.0, "naive_a": 0.0, "val_abs": 0.0, "val_a": 0.0}
    for item in items:
        h = hist.get(item, {})
        periods = sorted(p for (i, p) in forecasts if i == item and p in h)
        missing_actuals = sorted(p for (i, p) in forecasts if i == item and p not in h)
        if not periods:
            rows.append({"item": item, "periods": 0, "flags": ["NO_ACTUALS"], "missing_actual_periods": missing_actuals})
            continue
        a = [h[p] for p in periods]
        f = [forecasts[(item, p)] for p in periods]
        err = [fi - ai for fi, ai in zip(f, a)]
        sa, sf, sabs = sum(a), sum(f), sum(abs(e) for e in err)
        mad = sabs / len(err)
        mape_terms = [abs(e) / ai for e, ai in zip(err, a) if ai > 0]
        all_p = sorted(h)
        naive = []
        for p, ai in zip(periods, a):
            prev = [q for q in all_p if q < p]
            if prev:
                naive.append((abs(h[prev[-1]] - ai), ai))
        naive_wape = sum(x for x, _ in naive) / sum(y for _, y in naive) if naive and sum(y for _, y in naive) else None
        wape = sabs / sa if sa else None
        third = max(1, len(err) // 3)
        def b(xs, ys):
            return (sum(xs) - sum(ys)) / sum(ys) if sum(ys) else None
        first_b, last_b = b(f[:third], a[:third]), b(f[-third:], a[-third:])
        cls, adi, cv2 = demand_class([h[p] for p in all_p], pol)
        cost = unit_cost.get(item)
        flags = []
        bias = (sf - sa) / sa if sa else None
        ts = sum(err) / mad if mad else 0.0
        if bias is not None and abs(ts) > pol["tracking_signal_limit"] and abs(bias) * 100 >= pol["bias_alert_pct"]:
            flags.append("OVER_FORECAST" if bias > 0 else "UNDER_FORECAST")
        if naive_wape is not None and wape is not None and wape > naive_wape:
            flags.append("WORSE_THAN_NAIVE")
        if first_b is not None and last_b is not None and abs(last_b - first_b) * 100 >= pol["drift_alert_points"]:
            flags.append("ERROR_DRIFTING")
        if cls in ("intermittent", "lumpy"):
            flags.append("INTERMITTENT_DEMAND")
        if len(all_p) < pol["min_periods"]:
            flags.append("SHORT_HISTORY")
        row = {
            "item": item, "description": (names or {}).get(item, ""), "periods": len(periods),
            "actual": round(sa, 2), "forecast": round(sf, 2),
            "wape_pct": pct(wape), "mape_pct": pct(sum(mape_terms) / len(mape_terms)) if mape_terms else None,
            "mape_periods_skipped_zero_actual": len(err) - len(mape_terms),
            "bias_pct": pct(bias), "tracking_signal": round(ts, 2),
            "naive_wape_pct": pct(naive_wape),
            "fva_points": round(100 * (naive_wape - wape), 1) if naive_wape is not None and wape is not None else None,
            "bias_first_third_pct": pct(first_b), "bias_last_third_pct": pct(last_b),
            "demand_class": cls, "adi": adi, "cv2": cv2,
            "error_value": round(sabs * cost, 2) if cost is not None else None,
            "flags": flags, "missing_actual_periods": missing_actuals,
        }
        rows.append(row)
        tot["a"] += sa; tot["f"] += sf; tot["abs"] += sabs
        tot["naive_abs"] += sum(x for x, _ in naive); tot["naive_a"] += sum(y for _, y in naive)
        if cost is not None:
            tot["val_abs"] += sabs * cost; tot["val_a"] += sa * cost
    scored = [r for r in rows if r.get("error_value") is not None]
    total_val = sum(r["error_value"] for r in scored)
    for r in scored:
        r["error_value_share_pct"] = round(100 * r["error_value"] / total_val, 1) if total_val else None
    focus = sorted(scored, key=lambda r: -r["error_value"]) if scored else sorted(
        [r for r in rows if r.get("periods")], key=lambda r: -(r["actual"] * (r["wape_pct"] or 0)))
    wape_all = tot["abs"] / tot["a"] if tot["a"] else None
    naive_all = tot["naive_abs"] / tot["naive_a"] if tot["naive_a"] else None
    return {
        "portfolio": {
            "items": len(items), "wape_pct": pct(wape_all),
            "value_weighted_wape_pct": pct(tot["val_abs"] / tot["val_a"]) if tot["val_a"] else None,
            "bias_pct": pct((tot["f"] - tot["a"]) / tot["a"]) if tot["a"] else None,
            "naive_wape_pct": pct(naive_all),
            "fva_points": round(100 * (naive_all - wape_all), 1) if naive_all is not None and wape_all is not None else None,
        },
        "focus_order": [r["item"] for r in focus],
        "items": rows,
    }


def to_md(res, currency=""):
    p = res["portfolio"]
    L = ["# Forecast backtest", "",
         f"Portfolio WAPE {p['wape_pct']}% (value-weighted {p['value_weighted_wape_pct']}%), bias {p['bias_pct']}%, "
         f"naive WAPE {p['naive_wape_pct']}%, FVA {p['fva_points']} points.", "",
         "| Item | WAPE % | Bias % | Track. signal | FVA pts | Class | Error value | Flags |", "|---|---|---|---|---|---|---|---|"]
    by = {r["item"]: r for r in res["items"]}
    for i in res["focus_order"] + [r["item"] for r in res["items"] if r["item"] not in res["focus_order"]]:
        r = by[i]
        ev = f"{currency} {r['error_value']:,.0f}" if r.get("error_value") is not None else ""
        L.append(f"| {i} {r.get('description', '')} | {r.get('wape_pct')} | {r.get('bias_pct')} | {r.get('tracking_signal')} | "
                 f"{r.get('fva_points')} | {r.get('demand_class')} | {ev} | {', '.join(r['flags'])} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("actuals")
    ap.add_argument("forecasts")
    ap.add_argument("--items")
    ap.add_argument("--policy", default=str(HERE / "assets" / "backtest_policy.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    pol = json.loads(Path(a.policy).read_text())
    try:
        actuals = load_series(a.actuals, ("actual", "actuals", "sales", "demand", "qty", "units"))
        forecasts = load_series(a.forecasts, ("forecast", "fcst", "prediction"))
        cost, names = {}, {}
        if a.items:
            header, rows = read_rows(a.items)
            ic = pick(header, ITEM_COLS, "item", a.items)
            for r in rows:
                if r.get("unit_cost"):
                    cost[messy.code(r[ic])] = num(r["unit_cost"], a.items)
                names[messy.code(r[ic])] = r.get("description", "")
        res = backtest(actuals, forecasts, pol, cost, names)
    except (InputError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res, pol.get("currency", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
