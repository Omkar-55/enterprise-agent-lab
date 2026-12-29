#!/usr/bin/env python3
"""Check a SOC 2 evidence index against a control set for an audit window.

Finds missing periods, late evidence, missing or self approvals (segregation of
duties), unapproved items, and leavers whose access was removed late or not at all.

Usage:
  evidence_check.py evidence.csv --start 2026-07-01 --end 2026-12-31 \
      [--controls assets/controls.json] [--terminations t.csv --removals r.csv] [--format json|md]

evidence.csv columns: control_id, period, collected_date, owner, approver, approved, file
  period: 2026-Q3, 2026-10 (month) or 2026 (year)
terminations.csv: employee, termination_date
removals.csv: employee, system, removed_date
Exit code 1 when any high-severity finding exists.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, timedelta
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

HERE = Path(__file__).resolve().parent.parent


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y")


def d(s):
    """ISO dates (with or without a time) or day first (08/10/2026, 08-Oct-2026). Month-first dates are not guessed."""
    t = (s or "").strip()
    if not t:
        return None
    if len(t) > 10 and t[4:5] == "-":
        t = t[:10]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"date {t!r} is not one this script reads; use YYYY-MM-DD or DD/MM/YYYY")


def norm(s):
    """Names and words compared ignoring case, punctuation and extra spaces: 'Priya  Nair' and 'Priya Nair.' are Priya Nair."""
    return " ".join(re.sub(r"[^\w\s]", " ", (s or "").lower()).split())


def ctrl_key(s):
    return re.sub(r"\s+", "", (s or "").upper())


APPROVED_WORDS = {"yes", "y", "true", "1", "approved", "ok"}


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}


def period_label(p):
    """Period labels as trackers write them: Q3 2026, Q3-2026 and 2026 Q3 are 2026-Q3; Jul 2026, July 2026 and
    07/2026 are 2026-07. Anything else is kept as written and will not match a due period."""
    t = (p or "").strip()
    m = re.fullmatch(r"(?i)q([1-4])[\s\-/]*(\d{4})|(\d{4})[\s\-/]*q([1-4])", t)
    if m:
        q, y = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        return f"{y}-Q{q}"
    m = re.fullmatch(r"(?i)([a-z]{3})[a-z]*[\s\-/]+(\d{4})", t)
    if m and m.group(1).lower() in _MONTHS:
        return f"{m.group(2)}-{_MONTHS[m.group(1).lower()]:02d}"
    m = re.fullmatch(r"(\d{1,2})[/\-](\d{4})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    return t


def periods(freq, start, end):
    """(label, period_start, period_end) for every period overlapping the window."""
    out = []
    if freq == "monthly":
        y, m = start.year, start.month
        while date(y, m, 1) <= end:
            ps = date(y, m, 1)
            pe = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
            out.append((f"{y}-{m:02d}", ps, pe))
            y, m = y + (m == 12), m % 12 + 1
    elif freq == "quarterly":
        y, q = start.year, (start.month - 1) // 3 + 1
        while date(y, 3 * q - 2, 1) <= end:
            ps = date(y, 3 * q - 2, 1)
            pe = date(y + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
            out.append((f"{y}-Q{q}", ps, pe))
            y, q = y + (q == 4), q % 4 + 1
    elif freq == "annual":
        for y in range(start.year, end.year + 1):
            out.append((str(y), date(y, 1, 1), date(y, 12, 31)))
    else:
        raise ValueError(f"unknown frequency {freq!r}")
    return out


def check(evidence, cfg, start, end, as_of=None, terminations=None, removals=None):
    as_of = as_of or end
    grace = cfg.get("grace_days_after_period", 15)
    by_ctrl = {}
    findings = []
    known = {c["id"] for c in cfg["controls"]}
    by_key = {ctrl_key(k): k for k in known}
    for r in evidence:
        cid = (r.get("control_id") or "").strip()
        cid = by_key.get(ctrl_key(cid), cid)  # cc6.2-ar is CC6.2-AR
        if cid not in known:
            findings.append({"severity": "low", "control": cid or "?", "issue": "evidence for a control not in the control set",
                             "detail": r.get("file", "")})
            continue
        by_ctrl.setdefault(cid, {}).setdefault(period_label(r.get("period")), []).append(r)

    controls_out = []
    for c in cfg["controls"]:
        exp = periods(c["frequency"], start, end)
        status = []
        for label, ps, pe in exp:
            due = pe + timedelta(days=grace)
            rows = by_ctrl.get(c["id"], {}).get(label, [])
            if not rows:
                if due >= as_of:
                    status.append({"period": label, "status": "not yet due", "due": due.isoformat()})
                    continue
                findings.append({"severity": "high", "control": c["id"], "period": label,
                                 "issue": "no evidence for this period", "detail": f"{c['title']}, due {due}"})
                status.append({"period": label, "status": "missing"})
                continue
            st = "ok"
            for r in rows:
                coll = d(r.get("collected_date"))
                owner, appr = norm(r.get("owner")), norm(r.get("approver"))
                if coll and coll > due:
                    findings.append({"severity": "medium", "control": c["id"], "period": label,
                                     "issue": f"collected {(coll - pe).days} days after period end (grace {grace})",
                                     "detail": r.get("file", "")})
                    st = "late"
                if coll and coll < ps:
                    findings.append({"severity": "medium", "control": c["id"], "period": label,
                                     "issue": "collected before the period started, so it cannot cover it",
                                     "detail": r.get("file", "")})
                    st = "issue"
                if c.get("requires_approval"):
                    if not appr:
                        findings.append({"severity": "high", "control": c["id"], "period": label,
                                         "issue": "no approver recorded", "detail": r.get("file", "")})
                        st = "issue"
                    elif appr == owner:
                        findings.append({"severity": "high", "control": c["id"], "period": label,
                                         "issue": "approver is the control owner (segregation of duties)",
                                         "detail": f"{r.get('owner')} approved own evidence"})
                        st = "issue"
                    elif norm(r.get("approved")) not in APPROVED_WORDS:
                        findings.append({"severity": "high", "control": c["id"], "period": label,
                                         "issue": "evidence not marked approved", "detail": r.get("file", "")})
                        st = "issue"
            status.append({"period": label, "status": st})
        controls_out.append({"id": c["id"], "title": c["title"], "frequency": c["frequency"], "periods": status})

    deprov = None
    if terminations is not None:
        max_days = cfg.get("deprovision_max_days", 1)
        systems = [norm(s) for s in cfg.get("deprovision_systems", [])]
        rem = {}
        for r in removals or []:
            rem[(norm(r.get("employee")), norm(r.get("system")))] = d(r.get("removed_date"))
        leavers = 0
        for t in terminations:
            td = d(t.get("termination_date"))
            if not td or td < start or td > end:
                continue
            leavers += 1
            emp = norm(t.get("employee"))
            for sname in systems:
                rd = rem.get((emp, sname))
                if rd is None:
                    findings.append({"severity": "high", "control": "deprovisioning", "issue": f"{sname} access never removed",
                                     "detail": f"{t.get('employee')} left {td}"})
                elif (rd - td).days > max_days:
                    findings.append({"severity": "high", "control": "deprovisioning",
                                     "issue": f"{sname} access removed {(rd - td).days} days after leaving (limit {max_days})",
                                     "detail": f"{t.get('employee')} left {td}, removed {rd}"})
        deprov = {"leavers_in_window": leavers, "systems_checked": systems}

    sev_rank = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (sev_rank[f["severity"]], f["control"], f.get("period", "")))
    due_periods = [p for c in controls_out for p in c["periods"] if p["status"] != "not yet due"]
    clean = sum(p["status"] == "ok" for p in due_periods)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat(), "as_of": as_of.isoformat()},
        "summary": {"periods_due": len(due_periods), "periods_clean": clean,
                    "readiness_pct": round(100 * clean / len(due_periods), 1) if due_periods else None,
                    "high": sum(f["severity"] == "high" for f in findings),
                    "medium": sum(f["severity"] == "medium" for f in findings),
                    "low": sum(f["severity"] == "low" for f in findings)},
        "controls": controls_out,
        "deprovisioning": deprov,
        "findings": findings,
    }


def read_csv(p):
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(CleanDictReader(f))


def to_md(res):
    s = res["summary"]
    lines = [f"# SOC 2 evidence check, {res['window']['start']} to {res['window']['end']}", "",
             f"Readiness: {s['periods_clean']}/{s['periods_due']} control periods clean ({s['readiness_pct']}%). "
             f"Findings: {s['high']} high, {s['medium']} medium, {s['low']} low.", "",
             "| Severity | Control | Period | Issue | Detail |", "|---|---|---|---|---|"]
    for f in res["findings"]:
        lines.append(f"| {f['severity']} | {f['control']} | {f.get('period', '')} | {f['issue']} | {f['detail']} |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("evidence")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--as-of", help="date the check is run (default: end); periods not yet due are skipped")
    ap.add_argument("--controls", default=str(HERE / "assets" / "controls.json"))
    ap.add_argument("--terminations")
    ap.add_argument("--removals")
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    if bool(a.terminations) != bool(a.removals):
        ap.error("--terminations and --removals go together")
    try:
        cfg = json.loads(Path(a.controls).read_text())
        res = check(read_csv(a.evidence), cfg, d(a.start), d(a.end), d(a.as_of) if a.as_of else None,
                    read_csv(a.terminations) if a.terminations else None, read_csv(a.removals) if a.removals else None)
    except (OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 1 if res["summary"]["high"] else 0


if __name__ == "__main__":
    sys.exit(main())
