#!/usr/bin/env python3
"""Build, buy or wait for an AI feature: the net value of each option over a horizon, the month each pays back, the
hard requirements each one meets or misses, and the volume at which building overtakes buying.

  build_buy_wait.py feature.json [--horizon 24] [--format json|md]

feature.json:
  feature, tasks_per_month, value_per_task_inr
  requirements: min_quality_pct, data_in_india (yes/no), launch_by_month, differentiating (yes/no)
  options.build and options.buy: setup_cost_inr, monthly_fixed_inr, cost_per_task_inr, quality_pct,
      months_to_launch, data_in_india, and for buy optionally exit_cost_inr
  options.wait (optional): months, expected_cost_drop_pct, applies_to (build or buy): the same option started after
      waiting, with its cost per task lower by the expected drop

Figures may be written as people write them (₹6,00,000, 92%, Yes, "3 months"). A blank figure stops the run rather
than being read as free. Costs start at launch; value starts the month after launch. The recommendation is the
option worth most among those that meet every requirement, or none, with the reasons.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

REQUIRED = ("setup_cost_inr", "monthly_fixed_inr", "cost_per_task_inr", "quality_pct", "months_to_launch")


class InputError(Exception):
    pass


def need(d, k, where, reader=messy.amount):
    v = d.get(k)
    if v is None or str(v).strip() == "":
        raise InputError(f"{where}: {k} is blank; give a figure (0 if it really is nothing)")
    try:
        return reader(v, f"{where} {k}")
    except ValueError as e:
        raise InputError(str(e)) from None


def months(v, field):
    t = re.sub(r"\s*(months?|mo)\.?$", "", str(v).strip(), flags=re.I)
    return messy.integer(t, field)


def yes(v, field):
    r = messy.yes_no(v)
    if r is None:
        raise ValueError(f"{field}: {v!r} is neither yes nor no")
    return r


def read_option(o, name):
    out = {k: need(o, k, name) for k in ("setup_cost_inr", "monthly_fixed_inr", "cost_per_task_inr")}
    out["quality_pct"] = need(o, "quality_pct", name, messy.percent)
    out["months_to_launch"] = need(o, "months_to_launch", name, months)
    out["data_in_india"] = need(o, "data_in_india", name, yes) if "data_in_india" in o else None
    out["exit_cost_inr"] = messy.amount(o.get("exit_cost_inr"), f"{name} exit_cost_inr") if o.get("exit_cost_inr") not in (None, "") else None
    return out


def line(o, tasks, value, horizon):
    """(monthly net after launch, net value over the horizon, payback month or None)."""
    per_month = tasks * value - o["monthly_fixed_inr"] - tasks * o["cost_per_task_inr"]
    live = max(0, horizon - o["months_to_launch"])
    net = live * per_month - o["setup_cost_inr"]
    pay = None
    if per_month > 0:
        k = math.ceil(o["setup_cost_inr"] / per_month - 1e-9) if o["setup_cost_inr"] > 0 else 1
        k = max(k, 1)
        if o["months_to_launch"] + k <= horizon:
            pay = o["months_to_launch"] + k
    return per_month, net, pay


def assess(f, horizon):
    try:
        tasks = need(f, "tasks_per_month", "feature")
        value = need(f, "value_per_task_inr", "feature")
        req = f.get("requirements", {})
        min_q = messy.percent(req.get("min_quality_pct"), "min_quality_pct") if req.get("min_quality_pct") not in (None, "") else None
        india = yes(req["data_in_india"], "data_in_india") if req.get("data_in_india") not in (None, "") else False
        by = months(req["launch_by_month"], "launch_by_month") if req.get("launch_by_month") not in (None, "") else None
        diff = yes(req["differentiating"], "differentiating") if req.get("differentiating") not in (None, "") else False
        raw = {messy.snake(k): v for k, v in f.get("options", {}).items()}
        opts = {n: read_option(raw[n], n) for n in ("build", "buy") if n in raw}
        if not opts:
            raise InputError("options: give at least build or buy")
        if "wait" in raw:
            w = raw["wait"]
            base = messy.match(w.get("applies_to"), list(opts))
            if base is None:
                raise InputError(f"wait applies_to {w.get('applies_to')!r}: name build or buy")
            drop = need(w, "expected_cost_drop_pct", "wait", messy.percent)
            if not 0 <= drop < 100:
                raise InputError(f"wait expected_cost_drop_pct {drop:g} is not a percentage below 100")
            wm = need(w, "months", "wait", months)
            o = dict(opts[base])
            o["cost_per_task_inr"] = o["cost_per_task_inr"] * (1 - drop / 100)
            o["months_to_launch"] = wm + o["months_to_launch"]
            o["waits_for"] = {"months": wm, "then": base, "cost_drop_pct": drop}
            opts["wait"] = o
    except ValueError as e:
        raise InputError(str(e)) from None

    result = {}
    for n, o in opts.items():
        per_month, net, pay = line(o, tasks, value, horizon)
        failed = []
        if min_q is not None and o["quality_pct"] < min_q:
            failed.append(f"quality {o['quality_pct']:g}% is below the {min_q:g}% minimum")
        if india and o["data_in_india"] is not True:
            failed.append("data is not kept in India" if o["data_in_india"] is False else "no answer on keeping data in India")
        if by is not None and o["months_to_launch"] > by:
            failed.append(f"launches in month {o['months_to_launch']}, after the month {by} deadline")
        notes = []
        if n != "build" and o.get("exit_cost_inr"):
            notes.append(f"leaving the vendor later costs {o['exit_cost_inr']:,.0f}")
        if n == "wait":
            notes.append(f"assumes the cost per task falls {o['waits_for']['cost_drop_pct']:g}%; value is lost while waiting")
        result[n] = {"net_value_inr": round(net, 2), "monthly_net_after_launch_inr": round(per_month, 2),
                     "payback_month": pay, "launch_month": o["months_to_launch"], "gates_passed": not failed,
                     "gates_failed": failed, "notes": notes, **({"waits_for": o["waits_for"]} if n == "wait" else {})}
    passing = [n for n, r in result.items() if r["gates_passed"]]
    if passing:
        best = max(passing, key=lambda n: result[n]["net_value_inr"])
        others = sorted((n for n in result if n != best), key=lambda n: -result[n]["net_value_inr"])
        why = [f"worth {result[best]['net_value_inr']:,.0f} over {horizon} months and meets every requirement"]
        for n in others:
            r = result[n]
            why.append(f"{n}: " + ("; ".join(r["gates_failed"]) if r["gates_failed"] else
                                   f"worth {result[best]['net_value_inr'] - r['net_value_inr']:,.0f} less"))
        rec = {"option": best, "why": why}
        runner = next((n for n in others if result[n]["gates_passed"]), None)  # the best option that also passes
        if runner:
            gap = result[best]["net_value_inr"] - result[runner]["net_value_inr"]
            if abs(result[best]["net_value_inr"]) > 0 and gap < 0.05 * abs(result[best]["net_value_inr"]):
                rec["close_call"] = (f"{best} leads {runner} by {gap:,.0f}, under 5% of its value; "
                                     "a small change in the assumptions could reverse it")
    else:
        rec = {"option": "none", "why": [f"{n}: " + "; ".join(r["gates_failed"]) for n, r in result.items()]}
    if diff and rec["option"] in ("buy", "wait") and "build" in result:
        rec.setdefault("caution", "the feature is marked differentiating: a bought tool is also available to competitors")
    cross = None
    if "build" in opts and "buy" in opts:
        b, u = opts["build"], opts["buy"]
        lb, lu = max(0, horizon - b["months_to_launch"]), max(0, horizon - u["months_to_launch"])
        a1, c1 = lb * (value - b["cost_per_task_inr"]), -lb * b["monthly_fixed_inr"] - b["setup_cost_inr"]
        a2, c2 = lu * (value - u["cost_per_task_inr"]), -lu * u["monthly_fixed_inr"] - u["setup_cost_inr"]
        if a1 != a2:
            v = (c2 - c1) / (a1 - a2)
            if v > 0:
                cross = {"tasks_per_month": round(v), "above_it": "build" if a1 > a2 else "buy",
                         "now": round(tasks)}
    return {"feature": f.get("feature"), "horizon_months": horizon, "recommendation": rec, "options": result,
            "build_overtakes_buy": cross}


def to_md(res):
    r = res["recommendation"]
    L = [f"# Build, buy or wait: {res['feature']}", "", f"**Recommendation: {r['option']}.** " + "; ".join(r["why"]) + "."]
    if r.get("close_call"):
        L.append(f"Close call: {r['close_call']}.")
    if r.get("caution"):
        L.append(f"Caution: {r['caution']}.")
    L += ["", "| Option | Net value | Monthly net after launch | Launch month | Pays back | Requirements |", "|---|---|---|---|---|---|"]
    for n, o in res["options"].items():
        L.append(f"| {n} | {o['net_value_inr']:,.0f} | {o['monthly_net_after_launch_inr']:,.0f} | {o['launch_month']} | "
                 f"{o['payback_month'] or 'not in horizon'} | {'met' if o['gates_passed'] else '; '.join(o['gates_failed'])} |")
    c = res["build_overtakes_buy"]
    if c:
        L += ["", f"Above {c['tasks_per_month']:,} tasks a month, {c['above_it']} is worth more (now {c['now']:,})."]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("feature")
    ap.add_argument("--horizon", type=int, default=24)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = assess(messy.read_json(a.feature), a.horizon)
    except (OSError, KeyError, ValueError, InputError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
