#!/usr/bin/env python3
"""Which steps may an AI agent take on its own? A level for each action, from the cost of a mistake and
whether it can be undone, checked against the agent's tested error rate.

  autonomy.py actions.csv [--policy autonomy_policy.json] [--format json|md]

actions.csv columns (header names are read loosely: "Max Money (INR)" is max_money_inr):
  action          short name of the step
  undo            can it be undone? yes / no / "within 24 hours"
  reaches         who sees the result: self, internal, customer, external, public
  max_money_inr   most money one action can move or commit (blank or 0 for none)
  data            the most sensitive data it touches: none, internal, personal, sensitive
  per_day         how many times a day the agent would take it
  eval_cases      tested cases behind the error rate (blank if none)
  error_rate_pct  share of tested cases it got wrong, in percent (0.5 or 0.5%)

Levels, strictest first: never (a person must do it), approve (a person approves each one), auto_log (acts alone,
logged and sampled), auto (acts alone). The blast radius sets the level; the evidence can only make it stricter.
Anything the script can't place is treated as the riskier reading and reported in warnings.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "autonomy_policy.json"
ORDER = ["auto", "auto_log", "approve", "never"]
COLUMN_ALIASES = {"max_money": "max_money_inr", "money_inr": "max_money_inr", "money": "max_money_inr",
                  "error_rate": "error_rate_pct", "error_pct": "error_rate_pct", "errors_pct": "error_rate_pct",
                  "tested_cases": "eval_cases", "cases_tested": "eval_cases", "volume_per_day": "per_day",
                  "reversible": "undo", "can_undo": "undo", "reach": "reaches", "name": "action", "step": "action"}


class InputError(Exception):
    pass


def stricter(a, b):
    return a if ORDER.index(a) >= ORDER.index(b) else b


def read_undo(v):
    """(reversible, window text). 'within 24 hours' is reversible within that window; an unknown answer is not."""
    t = (v or "").strip()
    yn = messy.yes_no(t)
    if yn is not None:
        return yn, None
    if re.search(r"\b(within|up to|until)\b|\d+\s*(h|hr|hrs|hours?|days?|minutes?|mins?)\b", t, re.I):
        return True, t
    return None, t


def place(value, ranks, aliases, worst, what, warnings, action):
    k = messy.match(value, ranks, {a: v for a, v in aliases.items()})
    if k is None:
        warnings.append(f"{action}: {what} {value!r} is not one the policy knows; treated as {worst!r}")
        return worst
    return k


def assess(rows, pol):
    out, warnings = [], []
    rr, dr = pol["reach_rank"], pol["data_rank"]
    worst_reach = max(rr, key=rr.get)
    worst_data = max(dr, key=dr.get)
    ev = pol["evidence"]
    for i, r in enumerate(rows, start=2):
        name = r.get("action") or f"row {i}"
        if not r.get("action"):
            raise InputError(f"row {i}: no action name")
        reach = place(r.get("reaches", ""), rr, pol.get("reach_aliases", {}), worst_reach, "reach", warnings, name)
        data = place(r.get("data") or "none", dr, pol.get("data_aliases", {}), worst_data, "data", warnings, name)
        reversible, window = read_undo(r.get("undo"))
        if reversible is None:
            warnings.append(f"{name}: undo {r.get('undo')!r} is not yes, no or a time window; treated as not reversible")
            reversible = False
        try:
            money = messy.amount(r.get("max_money_inr"), f"{name} max_money_inr") or 0.0
            per_day = messy.amount(r.get("per_day"), f"{name} per_day")
            cases = messy.integer(r.get("eval_cases"), f"{name} eval_cases")
            err = messy.percent(r.get("error_rate_pct"), f"{name} error_rate_pct")
        except ValueError as e:
            raise InputError(str(e)) from None
        if err is not None and not 0 <= err <= 100:
            raise InputError(f"{name}: error_rate_pct {err:g} is not a percentage")
        R, D = rr[reach], dr[data]
        reasons = []
        level = "auto"
        if D >= dr["sensitive"] and R >= rr["customer"]:
            level, _ = "never", reasons.append(f"{data} data would leave the company ({reach})")
        if money > pol["never_alone_above_inr"]:
            level, _ = "never", reasons.append(f"moves up to {money:,.0f}, above the {pol['never_alone_above_inr']:,} limit for any agent")
        if level != "never":
            if not reversible and (R >= rr["customer"] or money > 0):
                level, _ = "approve", reasons.append(f"cannot be undone and {'moves money' if money > 0 else 'reaches ' + reach}")
            if R >= rr["public"]:
                level, _ = "approve", reasons.append("the result is public")
            if money > pol["approve_each_above_inr"]:
                level, _ = "approve", reasons.append(f"moves up to {money:,.0f}, above the {pol['approve_each_above_inr']:,} approval limit")
        if level == "auto":
            why = [w for w, c in ((f"reaches {reach}", R >= rr["customer"]), ("moves money", money > 0),
                                  (f"touches {data} data", D >= dr["personal"]), ("cannot be undone", not reversible)) if c]
            if why:
                level = "auto_log"
                reasons.append("acts alone but logged, because it " + ", ".join(why))
        blast_level = level
        enough = None
        if level in ("auto", "auto_log"):
            need_err = ev["max_error_pct"][level]
            if cases is None or err is None:
                enough = False
                reasons.append(f"no tested cases yet; needs {ev['min_tested_cases']} tested cases with at most {need_err:g}% wrong "
                               "before it runs without a person")
            elif cases < ev["min_tested_cases"]:
                enough = False
                reasons.append(f"only {cases} tested cases; needs {ev['min_tested_cases']}")
            elif err > need_err:
                enough = False
                reasons.append(f"gets {err:g}% of tested cases wrong; {level} allows {need_err:g}%")
            else:
                enough = True
            if not enough:
                level = "approve"
                reasons[:] = [x.replace("acts alone but logged", f"could act alone ({blast_level})", 1) for x in reasons]
        if not reasons:
            reasons.append("internal, reversible, no money and no personal data")
        cost = None
        if money > 0 and per_day is not None and err is not None:
            cost = round(per_day * 30 * err / 100 * money, 2)
        item = {"action": name, "level": level, "level_from_blast_radius": blast_level, "reasons": reasons,
                "blast_radius": {"reaches": reach, "data": data, "max_money_inr": money, "reversible": reversible,
                                 "undo_window": window},
                "evidence": {"eval_cases": cases, "error_rate_pct": err, "enough": enough},
                "expected_monthly_error_cost_inr": cost}
        if level == "approve" and blast_level in ("auto", "auto_log"):
            item["to_step_down"] = (f"test {ev['min_tested_cases']}+ cases with at most "
                                    f"{ev['max_error_pct'][blast_level]:g}% wrong to allow {blast_level}")
        out.append(item)
    counts = {lv: sum(a["level"] == lv for a in out) for lv in ORDER}
    return {"counts": counts, "actions": out, "warnings": warnings}


def read_actions(path):
    rows, _ = messy.read_rows(path)
    fixed = []
    for r in rows:
        fixed.append({COLUMN_ALIASES.get(k, k): v for k, v in r.items()})
    if not fixed:
        raise InputError(f"{Path(path).name}: no actions")
    return fixed


def to_md(res, pol):
    L = ["# Agent autonomy", "", " · ".join(f"{k}: {v}" for k, v in res["counts"].items()), "",
         "| Action | Level | Why | Error cost a month if unchecked |", "|---|---|---|---|"]
    for a in res["actions"]:
        c = f"{a['expected_monthly_error_cost_inr']:,.0f}" if a["expected_monthly_error_cost_inr"] is not None else "-"
        L.append(f"| {a['action']} | {a['level']} | {'; '.join(a['reasons'])} | {c} |")
    L += ["", "Levels: " + "; ".join(f"**{k}** {v}" for k, v in pol["levels"].items()) + "."]
    if res["warnings"]:
        L += ["", "**Read as the riskier option:** " + "; ".join(res["warnings"])]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("actions")
    ap.add_argument("--policy", default=str(DEFAULT_POLICY))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        pol = json.loads(Path(a.policy).read_text(encoding="utf-8"))
        res = assess(read_actions(a.actions), pol)
    except (OSError, KeyError, ValueError, InputError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == "json" else to_md(res, pol))
    return 1 if res["counts"]["never"] else 0


if __name__ == "__main__":
    sys.exit(main())
