#!/usr/bin/env python3
"""Daily supply chain exception report.

Joins purchase orders, inventory positions and in-transit shipments, and lists
what needs action today: late or short-shipped POs, delayed shipments, tracking
that went quiet, SKUs that will run out before replenishment lands, stock below
safety level, and excess stock. Each exception gets a severity (stock-out
impact drives it), a root-cause bucket, an owner team and a suggested action.
Also prints an on-time-in-full (OTIF) score per supplier.

Standard library only.

Usage:
  exceptions.py --pos purchase_orders.csv --inventory inventory.csv
                [--shipments shipments.csv] --as-of 2026-12-28
                [--thresholds thresholds.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime as _dt
from datetime import date, datetime, timedelta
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

DEFAULT_THRESHOLDS = Path(__file__).resolve().parent.parent / "assets" / "thresholds.json"
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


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

def _d(s, field, row_id):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return parse_date(s, f"{row_id} {field}")
    except ValueError as e:
        raise InputError(str(e)) from None


def _n(s, field, row_id, default=None):
    s = (s or "").strip().replace(",", "")
    if not s:
        if default is None:
            raise InputError(f"{row_id}: missing {field}")
        return default
    try:
        return float(s)
    except ValueError:
        raise InputError(f"{row_id}: {field} is not a number: {s!r}") from None


def read_csv(path, required, what=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        missing = [c for c in required if c not in (r.fieldnames or [])]
        if missing:
            raise InputError(f"{Path(path).name}: missing columns {missing}; found {r.fieldnames}")
        rows = [row for row in r if any((v or "").strip() for v in row.values())]
    for row in rows:  # sku-oil-1l and 'SKU-OIL-1L ' are the same SKU; PO ids the same way
        for k in ("sku", "po_id", "shipment_id"):
            if k in row:
                row[k] = messy.code(row[k])
    if what and not rows:
        raise InputError(f"{Path(path).name}: no {what} rows")
    return rows


def analyze(pos, inv, ships, as_of, th):
    ex = []
    owners = th["owners"]

    def add(kind, sev, ref, sku, cause, detail, action, **extra):
        ex.append({"type": kind, "severity": sev, "ref": ref, "sku": sku, "root_cause": cause,
                   "owner": owners.get(cause, cause), "detail": detail, "action": action, **extra})

    # ---- inventory position per SKU (summed across locations for cover) ----
    sku_pos = {}
    for r in inv:
        rid = f"inventory {r['sku']}@{r.get('location', '')}"
        sku = r["sku"]
        s = sku_pos.setdefault(sku, {"on_hand": 0.0, "safety": 0.0, "demand": 0.0, "lead": None, "desc": r.get("description", "")})
        s["on_hand"] += _n(r["on_hand"], "on_hand", rid)
        s["safety"] += _n(r.get("safety_stock"), "safety_stock", rid, 0.0)
        s["demand"] += _n(r["avg_daily_demand"], "avg_daily_demand", rid)
        lt = _n(r.get("lead_time_days"), "lead_time_days", rid, th["default_lead_time_days"])
        s["lead"] = lt if s["lead"] is None else max(s["lead"], lt)

    def cover_days(sku):
        s = sku_pos.get(sku)
        if not s or s["demand"] <= 0:
            return math.inf
        return s["on_hand"] / s["demand"]

    # ---- open supply per SKU (POs not fully received) ----
    incoming = defaultdict(list)  # sku -> [(eta, qty, ref)]
    supplier_stats = defaultdict(lambda: {"lines": 0, "on_time_in_full": 0})
    for r in pos:
        rid = r["po_id"]
        sku = r["sku"]
        ordered = _n(r["qty_ordered"], "qty_ordered", rid)
        received = _n(r.get("qty_received"), "qty_received", rid, 0.0)
        promised = _d(r["promised_date"], "promised_date", rid)
        received_on = _d(r.get("received_date"), "received_date", rid)
        if promised is None:
            add("PO_MISSING_DATE", "medium", rid, sku, "data", "PO has no promised date.", "Get a confirmed date from the supplier and update the PO.")
            continue
        open_qty = max(0.0, ordered - received)
        supplier = r.get("supplier", "?")
        if received_on or promised <= as_of:
            supplier_stats[supplier]["lines"] += 1
            if received_on and received_on <= promised and received >= ordered * (1 - th["short_ship_tolerance"]):
                supplier_stats[supplier]["on_time_in_full"] += 1
        if received_on and received < ordered * (1 - th["short_ship_tolerance"]):
            short = ordered - received
            add("PO_SHORT_SHIP", "medium", rid, sku, "supplier",
                f"{supplier} delivered {received:.0f} of {ordered:.0f} ({received / ordered:.0%} fill).",
                f"Ask {supplier} whether the {short:.0f} units are back-ordered or cancelled; reorder if cancelled.",
                supplier=supplier, short_qty=short)
        if open_qty > 0 and not received_on:
            eta = _d(r.get("revised_date"), "revised_date", rid) or promised
            incoming[sku].append((eta, open_qty, rid))
            late_by = (as_of - promised).days
            if late_by > th["late_po_grace_days"]:
                cover = cover_days(sku)
                revised = eta if eta != promised else None
                if cover == math.inf:
                    sev, cover_txt = "medium", ""
                else:
                    stockout = as_of + timedelta(days=math.floor(cover))
                    if revised:
                        margin = (stockout - revised).days  # days of stock left when the revised delivery lands
                        sev = "critical" if margin < 0 else ("high" if margin < 3 else "medium")
                        cover_txt = f"; stock runs out about {stockout.isoformat()}, revised delivery {revised.isoformat()}"
                    else:
                        sev = "critical" if cover < 7 else ("high" if cover < 14 else "medium")
                        cover_txt = f"; no revised date, stock covers {cover:.1f} days"
                add("PO_LATE", sev, rid, sku, "supplier",
                    f"{supplier} is {late_by} day(s) late on {open_qty:.0f} units{cover_txt}.",
                    f"Chase {supplier} for a firm ship date" + (" and look for a second source." if sev == "critical" else "."),
                    supplier=supplier, days_late=late_by)

    # ---- shipments in transit ----
    for r in ships or []:
        rid = r["shipment_id"]
        if (r.get("status") or "").strip().lower() in ("delivered", "closed"):
            continue
        planned = _d(r["planned_eta"], "planned_eta", rid)
        current = _d(r.get("current_eta"), "current_eta", rid) or planned
        sku = r.get("sku", "")
        carrier = r.get("carrier", "?")
        slip = (current - planned).days
        if r.get("po_id"):
            # the shipment carries a PO's open quantity; move that supply to the new ETA
            incoming[sku] = [(current if ref == r["po_id"] else eta, q, ref) for eta, q, ref in incoming[sku]]
        if slip >= th["shipment_delay_days"]:
            cover = cover_days(sku)
            sev = "critical" if cover < (current - as_of).days else ("high" if slip >= 5 else "medium")
            add("SHIPMENT_DELAYED", sev, rid, sku, "carrier",
                f"{carrier} ETA moved {slip} day(s) to {current.isoformat()} ({r.get('origin', '')} to {r.get('destination', '')}).",
                f"Ask {carrier} for the cause and a recovery plan" + ("; consider expediting the next order by air." if sev == "critical" else "."),
                carrier=carrier, days_slipped=slip)
        last_scan = (r.get("last_scan_at") or "").strip()
        if last_scan:
            try:
                ts = datetime.fromisoformat(last_scan.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                ts = datetime.combine(parse_date(last_scan, f"{r.get('shipment_id')} last_scan_at"), datetime.min.time())
            hours = (datetime.combine(as_of, datetime.min.time()) - ts).total_seconds() / 3600
            if hours > th["stale_scan_hours"]:
                add("TRACKING_STALE", "medium", rid, sku, "carrier",
                    f"No scan from {carrier} for {hours:.0f} hours.",
                    f"Ask {carrier} to confirm where the shipment is.", carrier=carrier, hours_since_scan=round(hours))

    # ---- stock-out projection per SKU ----
    for sku, s in sorted(sku_pos.items()):
        if s["demand"] <= 0:
            continue
        cover = s["on_hand"] / s["demand"]
        stockout = as_of + timedelta(days=math.floor(cover))
        arriving = sorted(incoming.get(sku, []))
        before = [a for a in arriving if a[0] <= stockout]
        if cover < s["lead"] and not before:
            gap_days = ((arriving[0][0] - stockout).days if arriving else None)
            sev = "critical"  # stock runs out before any supply lands
            detail = f"{s['on_hand']:.0f} on hand covers {cover:.1f} days (stock-out about {stockout.isoformat()}); "
            detail += (f"next supply {arriving[0][2]} lands {arriving[0][0].isoformat()}, {gap_days} day(s) after." if arriving else "no open supply.")
            add("STOCKOUT_RISK", sev, sku, sku, "planning", detail,
                "Expedite open supply or rebalance stock from another location." if arriving else
                f"Raise a PO now; lead time is {s['lead']:.0f} days.",
                cover_days=round(cover, 1), projected_stockout=stockout.isoformat())
        elif s["on_hand"] < s["safety"]:
            add("BELOW_SAFETY_STOCK", "low", sku, sku, "planning",
                f"{s['on_hand']:.0f} on hand is below safety stock {s['safety']:.0f}; supply arrives in time.",
                "Watch; no action unless demand rises.", cover_days=round(cover, 1))
        elif cover > th["excess_cover_days"]:
            add("EXCESS_STOCK", "low", sku, sku, "planning",
                f"{cover:.0f} days of cover ({s['on_hand']:.0f} units).",
                "Pause open POs for this SKU or move stock to where it sells.", cover_days=round(cover, 1))

    ex.sort(key=lambda e: (SEV_ORDER[e["severity"]], e["type"], e["ref"]))
    otif = {k: {"lines_due": v["lines"], "otif": round(v["on_time_in_full"] / v["lines"], 3) if v["lines"] else None}
            for k, v in sorted(supplier_stats.items())}
    counts = defaultdict(int)
    for e in ex:
        counts[e["severity"]] += 1
    by_owner = defaultdict(int)
    for e in ex:
        if e["severity"] in ("critical", "high"):
            by_owner[e["owner"]] += 1
    return {"as_of": as_of.isoformat(), "counts": dict(counts), "urgent_by_owner": dict(sorted(by_owner.items())),
            "exceptions": ex, "supplier_otif": otif}


def to_markdown(res):
    c = res["counts"]
    L = [f"# Supply chain exceptions, {res['as_of']}", "",
         f"**Critical:** {c.get('critical', 0)}  **High:** {c.get('high', 0)}  **Medium:** {c.get('medium', 0)}  **Low:** {c.get('low', 0)}", "",
         "| Severity | Type | Ref | SKU | Owner | Detail | Action |", "|---|---|---|---|---|---|---|"]
    L += [f"| {e['severity']} | {e['type']} | {e['ref']} | {e['sku']} | {e['owner']} | {e['detail']} | {e['action']} |" for e in res["exceptions"]]
    L += ["", "## Supplier OTIF (lines due so far)", "", "| Supplier | Lines due | OTIF |", "|---|---|---|"]
    pct = lambda x: 'n/a' if x is None else f'{x:.0%}'
    L += [f"| {k} | {v['lines_due']} | {pct(v['otif'])} |" for k, v in res["supplier_otif"].items()]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pos", required=True, type=Path)
    p.add_argument("--inventory", required=True, type=Path)
    p.add_argument("--shipments", type=Path)
    p.add_argument("--as-of", required=True, help="report date, YYYY-MM-DD")
    p.add_argument("--thresholds", type=Path, default=DEFAULT_THRESHOLDS)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        th = json.loads(a.thresholds.read_text())
        pos = read_csv(a.pos, ["po_id", "supplier", "sku", "qty_ordered", "promised_date"], "purchase order")
        inv = read_csv(a.inventory, ["sku", "on_hand", "avg_daily_demand"], "inventory")
        ships = read_csv(a.shipments, ["shipment_id", "planned_eta"]) if a.shipments else []
        res = analyze(pos, inv, ships, parse_date(a.as_of, '--as-of'), th)
    except (InputError, FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
