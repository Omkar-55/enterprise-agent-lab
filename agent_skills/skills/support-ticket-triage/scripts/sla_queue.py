#!/usr/bin/env python3
"""SLA clock and routing for labelled support tickets.

The agent (or a person) labels each ticket with a category and priority. This
script does the parts that must be exact: it validates the labels against the
policy, computes the first-response due time on the right calendar (24x7 for
some tiers, business hours with holidays for others), marks each ticket as
breached / at_risk / ok at a given time, assigns the owning team, and lists
which tickets should page on-call.

Standard library only.

Usage:
  sla_queue.py LABELLED.csv --now 2026-12-28T10:00:00+05:30 [--policy sla_policy.json]
               [--format json|md]

Required CSV columns: ticket_id, created_at (ISO 8601 with offset), customer_tier,
category, priority. Optional: subject, first_response_at, rationale.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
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

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "sla_policy.json"
REQUIRED = ["ticket_id", "created_at", "customer_tier", "category", "priority"]


class PolicyError(ValueError):
    pass


WARNINGS = []


def has_zone(s: str) -> bool:
    s = (s or "").strip()
    return s.endswith("Z") or bool(re.search(r"[+-]\d{2}:?\d{2}$", s))


def normalise(rows, policy):
    """p1 and 'P1 ' are P1; 'Enterprise ' is enterprise: match labels to the policy's own spelling, ignoring case and spaces."""
    keys = {"priority": list(policy["first_response_minutes"]), "customer_tier": list(policy["tiers"]),
            "category": list(policy["categories"])}
    for r in rows:
        for col, allowed in keys.items():
            v = (r.get(col) or "").strip()
            hit = [k for k in allowed if k.lower() == v.lower()]
            r[col] = hit[0] if hit else v


def parse_ts(s: str, tz) -> datetime:
    s = (s or "").strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%b-%Y %H:%M", "%d %b %Y %H:%M"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                pass
        else:
            raise ValueError(f"time {s!r} is not one this script reads; use ISO (2026-12-28T10:00:00+05:30) "
                             "or day first (28/12/2026 10:00)") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _tz(offset: str):
    sign = -1 if offset.startswith("-") else 1
    h, m = offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


class Calendar:
    def __init__(self, policy, tz):
        bh = policy["business_hours"]
        self.start = time.fromisoformat(bh["start"])
        self.end = time.fromisoformat(bh["end"])
        self.days = set(bh["days"])
        self.holidays = {date.fromisoformat(d) for d in policy.get("holidays", [])}
        self.tz = tz

    def is_working_day(self, d: date) -> bool:
        return d.weekday() in self.days and d not in self.holidays

    def add_business_minutes(self, t: datetime, minutes: int) -> datetime:
        remaining = timedelta(minutes=minutes)
        cur = t
        for _ in range(3660):  # at most ~10 years of days; guards bad policies
            d = cur.date()
            day_start = datetime.combine(d, self.start, self.tz)
            day_end = datetime.combine(d, self.end, self.tz)
            if not self.is_working_day(d) or cur >= day_end:
                cur = datetime.combine(d + timedelta(days=1), self.start, self.tz)
                continue
            if cur < day_start:
                cur = day_start
            available = day_end - cur
            if remaining <= available:
                return cur + remaining
            remaining -= available
            cur = datetime.combine(d + timedelta(days=1), self.start, self.tz)
        raise PolicyError("Business calendar has no working hours; check business_hours and holidays.")

    def business_minutes_between(self, a: datetime, b: datetime) -> float:
        """Working minutes from a to b (negative if b < a)."""
        if b < a:
            return -self.business_minutes_between(b, a)
        total = timedelta()
        d = a.date()
        while d <= b.date():
            if self.is_working_day(d):
                lo = max(a, datetime.combine(d, self.start, self.tz))
                hi = min(b, datetime.combine(d, self.end, self.tz))
                if hi > lo:
                    total += hi - lo
            d += timedelta(days=1)
        return total.total_seconds() / 60


def validate(rows, policy):
    errors = []
    cats = policy["categories"]
    pris = policy["first_response_minutes"]
    tiers = policy["tiers"]
    seen = set()
    for i, r in enumerate(rows, start=2):
        tid = r.get("ticket_id", "").strip()
        for col in REQUIRED:
            if not (r.get(col) or "").strip():
                errors.append(f"row {i} ({tid or '?'}): missing {col}")
        if tid in seen:
            errors.append(f"row {i}: duplicate ticket_id {tid}")
        seen.add(tid)
        if r.get("category") and r["category"] not in cats:
            errors.append(f"row {i} ({tid}): unknown category '{r['category']}'. Allowed: {sorted(cats)}")
        if r.get("priority") and r["priority"] not in pris:
            errors.append(f"row {i} ({tid}): unknown priority '{r['priority']}'. Allowed: {sorted(pris)}")
        if r.get("customer_tier") and r["customer_tier"] not in tiers:
            errors.append(f"row {i} ({tid}): unknown customer_tier '{r['customer_tier']}'. Allowed: {sorted(tiers)}")
    return errors


def build_queue(rows, policy, now):
    tz = now.tzinfo
    cal = Calendar(policy, tz)
    frac = policy["at_risk_remaining_fraction"]
    page = policy["page_oncall_when"]
    out = []
    for r in rows:
        created = parse_ts(r["created_at"], tz)
        if not has_zone(r["created_at"]):
            WARNINGS.append(f"{r['ticket_id']}: created_at {r['created_at']!r} has no time zone; read as {policy.get('timezone_offset', '+00:00')} "
                            "from the policy, so check the helpdesk export setting")
        tier, pri = r["customer_tier"], r["priority"]
        target = policy["first_response_minutes"][pri][tier]
        cal_kind = policy["tiers"][tier]["calendar"]
        if cal_kind == "24x7":
            due = created + timedelta(minutes=target)
            left = (due - now).total_seconds() / 60
        else:
            due = cal.add_business_minutes(created, target)
            left = cal.business_minutes_between(now, due) if now <= due else -cal.business_minutes_between(due, now)
        responded = (r.get("first_response_at") or "").strip()
        if responded:
            resp = parse_ts(responded, tz)
            if resp < created:
                WARNINGS.append(f"{r['ticket_id']}: first response {responded!r} is before the ticket was created; "
                                "the SLA result for this ticket cannot be trusted until the timestamps are fixed")
            status = "met" if resp <= due else "missed"
            left = None
        elif now > due:
            status = "breached"
        elif left <= frac * target:
            status = "at_risk"
        else:
            status = "ok"
        out.append({
            "ticket_id": r["ticket_id"],
            "subject": r.get("subject", ""),
            "customer_tier": tier,
            "category": r["category"],
            "priority": pri,
            "team": policy["categories"][r["category"]],
            "created_at": created.isoformat(),
            "first_response_due": due.isoformat(),
            "calendar": cal_kind,
            "target_minutes": target,
            "minutes_left": None if left is None else round(left, 1),
            "status": status,
            "page_oncall": status in ("breached", "at_risk", "ok") and pri in page["priority"] and tier in page["tiers"],
        })
    order = {"breached": 0, "at_risk": 1, "ok": 2, "missed": 3, "met": 4}
    out.sort(key=lambda x: (order[x["status"]], x["priority"], x["first_response_due"]))
    return out


def summarize(queue):
    teams = {}
    for t in queue:
        s = teams.setdefault(t["team"], {"open": 0, "breached": 0, "at_risk": 0})
        if t["status"] in ("breached", "at_risk", "ok"):
            s["open"] += 1
        if t["status"] in ("breached", "at_risk"):
            s[t["status"]] += 1
    return dict(sorted(teams.items()))


def to_markdown(res):
    L = [f"# Support queue at {res['now']}", "",
         f"**Open:** {res['counts']['open']}  **Breached:** {res['counts']['breached']}  "
         f"**At risk:** {res['counts']['at_risk']}  **Page on-call:** {', '.join(res['page_oncall']) or 'none'}", "",
         "| Ticket | Pri | Tier | Category | Team | Due | Left (min) | Status |", "|---|---|---|---|---|---|---|---|"]
    for t in res["queue"]:
        left = "" if t["minutes_left"] is None else f"{t['minutes_left']:.0f}"
        L.append(f"| {t['ticket_id']} | {t['priority']} | {t['customer_tier']} | {t['category']} | {t['team']} | {t['first_response_due'][:16].replace('T', ' ')} | {left} | {t['status']} |")
    L += ["", "## By team", "", "| Team | Open | Breached | At risk |", "|---|---|---|---|"]
    L += [f"| {k} | {v['open']} | {v['breached']} | {v['at_risk']} |" for k, v in res["by_team"].items()]
    for w in res.get("data_warnings", []):
        L.append(f"\n**Check:** {w}")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tickets", type=Path)
    p.add_argument("--now", required=True, help="ISO time to evaluate the SLA clock at, e.g. 2026-12-28T10:00:00+05:30")
    p.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    policy = json.loads(a.policy.read_text())
    tz = _tz(policy.get("timezone_offset", "+00:00"))
    with open(a.tickets, newline="", encoding="utf-8-sig") as f:
        reader = CleanDictReader(f)
        rows = [r for r in reader if any((v or "").strip() for v in r.values() if isinstance(v, str))]
        cols = reader.fieldnames or []
    missing = [c for c in REQUIRED if c not in cols]
    if missing or not rows:
        print(f"error: {a.tickets.name}: " + (f"missing columns {missing}" if missing else "no ticket rows"), file=sys.stderr)
        return 2
    normalise(rows, policy)
    errors = validate(rows, policy)
    if errors:
        print(json.dumps({"valid": False, "errors": errors}, indent=2))
        return 1
    try:
        now = parse_ts(a.now, tz)
        queue = build_queue(rows, policy, now)
    except (ValueError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    counts = {k: sum(1 for t in queue if t["status"] == k) for k in ("breached", "at_risk", "ok", "met", "missed")}
    counts["open"] = counts["breached"] + counts["at_risk"] + counts["ok"]
    res = {
        "valid": True,
        "now": now.isoformat(),
        "counts": counts,
        "page_oncall": [t["ticket_id"] for t in queue if t["page_oncall"]],
        "by_team": summarize(queue),
        "queue": queue,
    }
    if WARNINGS:
        res["data_warnings"] = list(WARNINGS)
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
