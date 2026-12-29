#!/usr/bin/env python3
"""Check a shift roster against working-time rules and coverage needs.

Per employee: hours per day and per week, rest between shifts, consecutive
working days, overlapping shifts, and overtime hours and cost. Per shift and
location: minimum headcount and minimum people with each required skill
(forklift licence, first aid). Shifts that cross midnight are handled.

Standard library only. Rules are configurable and are not legal advice.

Usage:
  roster.py roster.csv --staff staff.csv [--rules rules.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta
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

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "assets" / "rules.json"


def read(path):
    """Rows with the ways rosters are written read the same: e01 is E01, 04/01/2027 is 2027-01-04 (day first),
    6:00 AM is 06:00, 'Forklift, First Aid' is forklift;first_aid, ₹220 is 220. An unreadable value stops the run."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in CleanDictReader(f)]
    for r in rows:
        where = f"{Path(path).name} {r.get('employee_id', '?')}"
        if "employee_id" in r:
            r["employee_id"] = messy.code(r["employee_id"])
        if r.get("date"):
            r["date"] = messy.parse_date(r["date"], f"{where} date").isoformat()
        for k in ("start", "end"):
            if r.get(k):
                h, m = messy.parse_time(r[k], f"{where} {k}")
                r[k] = f"{h % 24:02d}:{m:02d}"
        if "skills" in r:
            r["skills"] = ";".join(messy.snake(x) for x in messy.split_list(r["skills"]))
        if r.get("hourly_rate"):
            r["hourly_rate"] = str(messy.amount(r["hourly_rate"], f"{where} hourly_rate"))
    return rows


def span(r):
    d = date.fromisoformat(r["date"])
    s = datetime.combine(d, time.fromisoformat(r["start"]))
    e = datetime.combine(d, time.fromisoformat(r["end"]))
    if e <= s:
        e += timedelta(days=1)  # crosses midnight
    return s, e


def check(roster, staff, rules):
    people = {s["employee_id"]: {"name": s.get("name", ""), "skills": {x for x in s.get("skills", "").split(";") if x},
                                 "rate": float(s.get("hourly_rate") or 0)} for s in staff}
    shifts = defaultdict(list)
    unknown = sorted({r["employee_id"] for r in roster} - set(people))
    for r in roster:
        s, e = span(r)
        shifts[r["employee_id"]].append({"start": s, "end": e, "date": r["date"], "shift": r.get("shift", ""), "location": r.get("location", "")})
    violations, overtime = [], []

    def v(emp, code, detail):
        violations.append({"employee_id": emp, "name": people.get(emp, {}).get("name", ""), "code": code, "detail": detail})

    for emp, ss in sorted(shifts.items()):
        ss.sort(key=lambda x: x["start"])
        per_day = defaultdict(float)
        for x in ss:
            per_day[x["date"]] += (x["end"] - x["start"]).total_seconds() / 3600
        for d, h in sorted(per_day.items()):
            if h > rules["max_hours_per_day"]:
                v(emp, "DAILY_HOURS", f"{h:g} h on {d} (limit {rules['max_hours_per_day']})")
        for a, b in zip(ss, ss[1:]):
            gap = (b["start"] - a["end"]).total_seconds() / 3600
            if gap < 0:
                v(emp, "OVERLAP", f"{a['date']} {a['shift']} overlaps {b['date']} {b['shift']}")
            elif 0 < gap < rules["min_rest_between_shifts_hours"]:
                v(emp, "SHORT_REST", f"{gap:g} h rest between {a['date']} {a['shift']} and {b['date']} {b['shift']} (min {rules['min_rest_between_shifts_hours']})")
        days = sorted({date.fromisoformat(d) for d in per_day})
        run = best = 1
        for a, b in zip(days, days[1:]):
            run = run + 1 if (b - a).days == 1 else 1
            best = max(best, run)
        if days and best > rules["max_consecutive_days"]:
            v(emp, "NO_WEEKLY_OFF", f"{best} consecutive working days (max {rules['max_consecutive_days']})")
        week_hours = defaultdict(float)
        for d, h in per_day.items():
            iso = date.fromisoformat(d).isocalendar()
            week_hours[(iso[0], iso[1])] += h
        for wk, h in sorted(week_hours.items()):
            if h > rules["max_hours_per_week"]:
                v(emp, "WEEKLY_HOURS", f"{h:g} h in week {wk[0]}-W{wk[1]:02d} (limit {rules['max_hours_per_week']})")
        ot = sum(max(0.0, h - rules["max_hours_per_day"]) for h in per_day.values())
        ot_week = sum(max(0.0, h - rules["max_hours_per_week"]) for h in week_hours.values())
        ot_hours = max(ot, ot_week)
        if ot_hours:
            rate = people.get(emp, {}).get("rate", 0)
            overtime.append({"employee_id": emp, "name": people.get(emp, {}).get("name", ""), "overtime_hours": ot_hours,
                             "overtime_cost": round(ot_hours * rate * rules["overtime_multiplier"], 2)})

    gaps = []
    for req in rules.get("coverage", []):
        dates = sorted({r["date"] for r in roster})
        for d in dates:
            st = datetime.combine(date.fromisoformat(d), time.fromisoformat(req["start"]))
            en = datetime.combine(date.fromisoformat(d), time.fromisoformat(req["end"]))
            if en <= st:
                en += timedelta(days=1)
            on = [emp for emp, ss in shifts.items() for x in ss if x["location"] == req["location"] and x["start"] <= st and x["end"] >= en]
            on = sorted(set(on))
            missing = []
            if len(on) < req["min_staff"]:
                missing.append(f"{len(on)} staff, need {req['min_staff']}")
            for skill, n in req.get("skills", {}).items():
                have = sum(1 for e in on if skill in people.get(e, {}).get("skills", set()))
                if have < n:
                    missing.append(f"{have} with {skill}, need {n}")
            if missing:
                gaps.append({"date": d, "location": req["location"], "shift": req["shift"], "on_shift": on, "missing": missing})
    return {"employees": len(shifts), "shifts": len(roster), "unknown_employees": unknown,
            "violations": violations, "coverage_gaps": gaps, "overtime": overtime,
            "overtime_cost_total": round(sum(o["overtime_cost"] for o in overtime), 2),
            "ok": not violations and not gaps and not unknown}


def to_markdown(res):
    L = ["# Roster check", "", f"{res['employees']} people, {res['shifts']} shifts. "
         f"{len(res['violations'])} rule breaks, {len(res['coverage_gaps'])} coverage gaps, overtime cost {res['overtime_cost_total']:,.0f}.", ""]
    if res["unknown_employees"]:
        L += [f"**Not in the staff list:** {', '.join(res['unknown_employees'])}", ""]
    L += ["## Coverage gaps", "", "| Date | Location | Shift | Missing |", "|---|---|---|---|"]
    L += [f"| {g['date']} | {g['location']} | {g['shift']} | {'; '.join(g['missing'])} |" for g in res["coverage_gaps"]] or ["| - | - | - | none |"]
    L += ["", "## Rule breaks", "", "| Employee | Rule | Detail |", "|---|---|---|"]
    L += [f"| {x['employee_id']} {x['name']} | {x['code']} | {x['detail']} |" for x in res["violations"]] or ["| - | - | none |"]
    if res["overtime"]:
        L += ["", "## Overtime", "", "| Employee | Hours | Cost |", "|---|---|---|"]
        L += [f"| {o['employee_id']} {o['name']} | {o['overtime_hours']:g} | {o['overtime_cost']:,.0f} |" for o in res["overtime"]]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("roster", type=Path)
    p.add_argument("--staff", type=Path, required=True)
    p.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        res = check(read(a.roster), read(a.staff), json.loads(a.rules.read_text()))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2, default=str) if a.format == "json" else to_markdown(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
