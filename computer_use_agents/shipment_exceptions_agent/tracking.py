"""Shipment exception rules, in plain code, on what the agent read from the carrier portals.

The agent reports each shipment's status line, last event, expected date and delivery date as shown, with
the page it read them on. `ground` re-reads that page and checks the values; `classify` decides what is
wrong and who acts: the customer (an address to confirm), the carrier (a stale scan, a missed pickup),
or the shipper's own team (customs papers, a late-delivery credit check).
"""

from __future__ import annotations

import csv
import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path


@dataclass
class Order:
    order_id: str
    customer: str
    email: str
    awb: str
    carrier: str
    promised: date
    tier: str


def load_orders(path: Path) -> list[Order]:
    with path.open(newline="") as f:
        return [Order(r["order_id"], r["customer"], r["email"], r["awb"], r["carrier"], date.fromisoformat(r["promised"]), r["tier"])
                for r in csv.DictReader(f)]


def parse_day(s: str) -> date | None:
    s = (s or "").strip()
    for fmt in ("%d %b %Y", "%d %b %Y %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_time(s: str) -> datetime | None:
    try:
        return datetime.strptime((s or "").strip(), "%d %b %Y %H:%M")
    except ValueError:
        return None


def page_text(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def ground(rec: dict, raw: str) -> list[str]:
    text = page_text(raw)
    problems = []
    for k in ("awb", "status", "last_event_time", "eta", "delivered_on"):
        v = (rec.get(k) or "").strip()
        if v and v != "-" and v not in text:
            problems.append(f"{k} '{v}' is not on the page")
    return problems


@dataclass
class Finding:
    order_id: str
    kind: str        # on_time, on_track, delivered_late, at_risk, address_issue, customs_hold, exception, stale, not_picked_up
    who: str         # nobody, customer, carrier, us
    detail: str


@dataclass
class Result:
    findings: list[Finding] = field(default_factory=list)

    def for_order(self, oid: str) -> list[Finding]:
        return [f for f in self.findings if f.order_id == oid]


def classify(orders: list[Order], records: dict[str, dict], as_of: datetime, stale_hours: int = 48) -> Result:
    res = Result()
    add = res.findings.append
    for o in orders:
        r = records.get(o.awb)
        if r is None:
            add(Finding(o.order_id, "not_checked", "us", "status could not be read and verified"))
            continue
        status = (r.get("status") or "").lower()
        event = (r.get("last_event") or "").lower()
        delivered = parse_day(r.get("delivered_on", ""))
        eta = parse_day(r.get("eta", ""))
        last = parse_time(r.get("last_event_time", ""))
        if "no information" in status:
            add(Finding(o.order_id, "not_picked_up", "carrier", f"{o.awb} has no scans; the carrier has not received it"))
            continue
        if delivered:
            if delivered <= o.promised:
                add(Finding(o.order_id, "on_time", "nobody", f"delivered {delivered:%d %b}, promised {o.promised:%d %b}"))
            else:
                late = (delivered - o.promised).days
                add(Finding(o.order_id, "delivered_late", "us" if o.tier == "Gold" else "nobody",
                            f"delivered {delivered:%d %b}, {late} day{'s' if late > 1 else ''} after the {o.promised:%d %b} promise"
                            + ("; Gold tier, check the late-delivery credit" if o.tier == "Gold" else "")))
            continue
        before = len(res.findings)
        both = f"{status} {event}"
        if "address" in both:
            add(Finding(o.order_id, "address_issue", "customer", f"carrier says: {r.get('last_event')}"))
        elif "customs" in both:
            add(Finding(o.order_id, "customs_hold", "us", f"carrier says: {r.get('last_event')}"))
        elif "exception" in both or "held" in status:
            add(Finding(o.order_id, "exception", "carrier", f"carrier says: {r.get('last_event')}"))
        if last and as_of - last > timedelta(hours=stale_hours):
            add(Finding(o.order_id, "stale", "carrier", f"no scan since {last:%d %b %H:%M} ({int((as_of - last).total_seconds() // 3600)} hours)"))
        if eta and eta > o.promised:
            add(Finding(o.order_id, "at_risk", "customer", f"carrier expects {eta:%d %b}, promised {o.promised:%d %b}"))
        elif eta and eta == as_of.date() and last and as_of - last > timedelta(hours=stale_hours):
            add(Finding(o.order_id, "at_risk", "customer", f"due today but no scan for {int((as_of - last).total_seconds() // 3600)} hours"))
        if len(res.findings) == before:
            add(Finding(o.order_id, "on_track", "nobody", f"{r.get('status')}, expected {eta:%d %b}" if eta else r.get("status", "")))
    return res
