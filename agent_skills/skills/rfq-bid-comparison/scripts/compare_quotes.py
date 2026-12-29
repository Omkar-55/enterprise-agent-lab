#!/usr/bin/env python3
"""Compare supplier quotes for an RFQ on landed, like-for-like cost.

Quotes arrive per box, per kg or per dozen, in different currencies, with
freight, minimum order quantities, payment terms, lead times and expiry
dates. This script puts them on one footing:

  - converts each quote line to the quantity the RFQ asks for (kg against g,
    dozen against each, a box with its pack size), rounding packs up to whole
    packs and lifting to the minimum order quantity;
  - adds freight and converts to the base currency with the rates file;
  - values payment terms with the policy's cost of capital (paying later is
    worth money);
  - flags missing items, units it cannot compare, expired quotes, and lead
    times that miss the RFQ's required-by date.

Only suppliers that quoted every item in comparable units with a valid quote
are ranked; the rest are listed with the reason. It also shows the cheapest
split award. A unit it cannot convert is never guessed. Standard library only.

Usage:
  compare_quotes.py rfq.csv quotes.csv --fx rates.json --as-of 2026-12-29 [--policy sourcing_policy.json] [--format json|md]
Exit code 1 when no supplier is comparable, 2 on bad input.
"""
import argparse
import csv
import json
import math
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

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "match_policy.json"




class InputError(Exception):
    pass


# conversion to a base unit per dimension
UNITS = {
    "each": ("count", 1), "ea": ("count", 1), "pcs": ("count", 1), "pc": ("count", 1), "piece": ("count", 1), "nos": ("count", 1),
    "no": ("count", 1), "unit": ("count", 1), "units": ("count", 1), "dozen": ("count", 12), "doz": ("count", 12),
    "kg": ("mass", 1000), "g": ("mass", 1), "gm": ("mass", 1), "tonne": ("mass", 1_000_000), "t": ("mass", 1_000_000), "mt": ("mass", 1_000_000),
    "m": ("length", 100), "metre": ("length", 100), "meter": ("length", 100), "cm": ("length", 1), "km": ("length", 100_000),
    "l": ("volume", 1000), "litre": ("volume", 1000), "liter": ("volume", 1000), "ml": ("volume", 1),
}


def unit(u):
    u = (u or "").strip().lower().rstrip(".")
    if u in UNITS:
        return UNITS[u]
    if u.endswith("s") and u[:-1] in UNITS:
        return UNITS[u[:-1]]
    return None


def num(v, what, default=None):
    t = str(v if v is not None else "").replace(",", "").strip()
    if not t:
        if default is not None:
            return default
        raise InputError(f"{what} is blank")
    try:
        return float(t)
    except ValueError:
        raise InputError(f"{what}: not a number: {v!r}") from None


def read(path, required):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        missing = [c for c in required if c not in (r.fieldnames or [])]
        if missing:
            raise InputError(f"{Path(path).name}: missing column(s) {', '.join(missing)}")
        rows = [dict(row, _line=r.line_num) for row in r]
    if not rows:
        raise InputError(f"{Path(path).name}: no rows")
    return rows


def quantity_in_quote_units(need_qty, need_unit, quote_unit, pack_size):
    """How many quote units cover the need, or None if the units cannot be compared.
    A pack (box, roll, bag) needs a pack size in the RFQ's unit."""
    nu, qu = unit(need_unit), unit(quote_unit)
    if pack_size:
        if nu is None:
            return None
        # pack_size is how many of the RFQ's unit one quote unit holds
        return need_qty / pack_size
    if nu and qu and nu[0] == qu[0]:
        return need_qty * nu[1] / qu[1]
    return None


def compare(rfq, quotes, fx, policy, as_of):
    items = {r["item_id"].strip(): {"description": r.get("description", ""), "qty": num(r["qty"], f"RFQ {r['item_id']} qty"),
                                    "unit": r["unit"].strip(), "required_by": parse_date(r["required_by"], f"RFQ {r['item_id']} required_by") if r.get("required_by") else None}
             for r in rfq}
    base = policy["base_currency"]
    sup = {}
    for q in quotes:
        name = q["supplier"].strip()
        s = sup.setdefault(name, {"supplier": name, "lines": {}, "freight": 0.0, "issues": [], "currency": None,
                                  "lead_time_days": 0, "payment_terms_days": None, "valid_until": None})
        cur = (q.get("currency") or base).strip().upper()
        if cur not in fx:
            raise InputError(f"{name}: no exchange rate for {cur} in the rates file")
        if s["currency"] and s["currency"] != cur:
            s["issues"].append(f"quotes in both {s['currency']} and {cur}")
        s["currency"] = cur
        rate = fx[cur]
        s["freight"] += num(q.get("freight"), f"{name} freight", 0.0) * rate
        lt = num(q.get("lead_time_days"), f"{name} lead_time_days", 0)
        s["lead_time_days"] = max(s["lead_time_days"], lt)
        pt = q.get("payment_terms_days")
        if pt:
            s["payment_terms_days"] = num(pt, f"{name} payment_terms_days")
        if q.get("valid_until"):
            vu = parse_date(q["valid_until"], f"{name} valid_until")
            s["valid_until"] = min(vu, s["valid_until"]) if s["valid_until"] else vu
        iid = q["item_id"].strip()
        if iid not in items:
            s["issues"].append(f"quoted {iid}, which is not in the RFQ")
            continue
        it = items[iid]
        price = num(q["unit_price"], f"{name} {iid} unit_price")
        pack = num(q.get("pack_size"), f"{name} {iid} pack_size", 0.0)
        n = quantity_in_quote_units(it["qty"], it["unit"], q.get("quote_unit") or it["unit"], pack)
        if n is None:
            s["lines"][iid] = {"status": "UNCOMPARABLE", "detail": f"quoted per {q.get('quote_unit')!r}, RFQ asks for {it['unit']!r}; give a pack size"}
            continue
        qu, nu = unit(q.get("quote_unit") or it["unit"]), unit(it["unit"])
        if pack or (qu and nu and qu[0] == "count" and qu[1] > nu[1]):
            n = math.ceil(n - 1e-9)  # whole packs: a box, or a dozen against pieces, is bought whole
        moq = num(q.get("moq"), f"{name} {iid} moq", 0.0)
        if moq and n < moq:
            s["issues"].append(f"{iid}: minimum order {moq:g} {q.get('quote_unit') or it['unit']}, need {n:g}")
            n = moq
        s["lines"][iid] = {"status": "OK", "quote_units": round(n, 4), "line_cost": round(n * price * rate, 2),
                           "unit_cost_in_rfq_unit": round(n * price * rate / it["qty"], 4)}
    out = []
    for s in sup.values():
        missing = [i for i in items if i not in s["lines"]]
        uncomparable = [i for i, l in s["lines"].items() if l["status"] == "UNCOMPARABLE"]
        expired = bool(s["valid_until"] and s["valid_until"] < as_of)
        late = [i for i, it in items.items() if it["required_by"] and (as_of.toordinal() + s["lead_time_days"]) > it["required_by"].toordinal()]
        goods = round(sum(l["line_cost"] for l in s["lines"].values() if l["status"] == "OK"), 2)
        landed = round(goods + s["freight"], 2)
        terms = s["payment_terms_days"] if s["payment_terms_days"] is not None else policy["default_payment_terms_days"]
        # paying later is worth money: the cost of capital over the extra days, against the default terms
        terms_value = round(landed * policy["cost_of_capital_pct_per_year"] / 100 * (terms - policy["default_payment_terms_days"]) / 365, 2)
        comparable = not missing and not uncomparable and not expired
        reasons = ([f"did not quote {', '.join(missing)}"] if missing else []) + \
                  ([f"cannot compare units for {', '.join(uncomparable)}"] if uncomparable else []) + \
                  ([f"quote expired on {s['valid_until'].isoformat()}"] if expired else [])
        out.append({"supplier": s["supplier"], "currency": s["currency"], "goods": goods, "freight": round(s["freight"], 2),
                    "landed_cost": landed, "payment_terms_days": terms, "payment_terms_value": terms_value,
                    "effective_cost": round(landed - terms_value, 2), "lead_time_days": s["lead_time_days"],
                    "late_for": late, "expired": expired, "comparable": comparable, "not_comparable_because": reasons,
                    "issues": s["issues"], "lines": s["lines"]})
    ranked = sorted([o for o in out if o["comparable"]], key=lambda o: (o["late_for"] != [], o["effective_cost"]))
    best = ranked[0] if ranked else None
    for i, o in enumerate(ranked):
        o["rank"] = i + 1
        o["vs_best"] = round(o["effective_cost"] - best["effective_cost"], 2)
    # cheapest valid quote per item, for a split award
    per_item = {}
    for iid in items:
        cands = [(o["lines"][iid]["line_cost"], o["supplier"]) for o in out
                 if iid in o["lines"] and o["lines"][iid]["status"] == "OK" and not o["expired"] and iid not in o["late_for"]]
        per_item[iid] = {"supplier": min(cands)[1], "line_cost": min(cands)[0]} if cands else None
    split_goods = sum(v["line_cost"] for v in per_item.values() if v) if all(per_item.values()) else None
    split_suppliers = sorted({v["supplier"] for v in per_item.values() if v})
    split_freight = sum(o["freight"] for o in out if o["supplier"] in split_suppliers) if split_goods is not None else None
    rec = None
    if best:
        rec = {"award_to": best["supplier"], "effective_cost": best["effective_cost"], "landed_cost": best["landed_cost"]}
        if best["late_for"]:
            rec["caution"] = f"every comparable supplier is late for {', '.join(best['late_for'])}"
    split = None
    if split_goods is not None and len(split_suppliers) > 1:
        split_landed = round(split_goods + split_freight, 2)
        split = {"suppliers": split_suppliers, "landed_cost": split_landed,
                 "saving_vs_single_award": round(best["landed_cost"] - split_landed, 2) if best else None,
                 "per_item": per_item, "note": "a split award pays each supplier's freight and adds a purchase order to manage"}
    return {"as_of": as_of.isoformat(), "base_currency": base, "recommendation": rec, "split_award": split,
            "suppliers": sorted(out, key=lambda o: (not o["comparable"], o.get("rank", 99), o["supplier"]))}


def to_md(res):
    c = res["base_currency"]
    L = [f"# Quote comparison, {res['as_of']}", ""]
    r = res["recommendation"]
    if r:
        L += [f"**Lowest comparable cost:** {r['award_to']}, {c} {r['effective_cost']:,.2f} after payment terms "
              f"(landed {r['landed_cost']:,.2f})." + (f" Caution: {r['caution']}." if r.get("caution") else ""), ""]
    else:
        L += ["**No supplier quoted every item in comparable units with a valid quote.** See the reasons below.", ""]
    L += ["| Supplier | Landed | Terms (days) | Terms worth | Effective | Lead time | Late for | Not comparable because |", "|---|---|---|---|---|---|---|---|"]
    for o in res["suppliers"]:
        L.append(f"| {o['supplier']} | {o['landed_cost']:,.2f} | {o['payment_terms_days']:g} | {o['payment_terms_value']:,.2f} | "
                 f"{o['effective_cost']:,.2f} | {o['lead_time_days']:g} | {', '.join(o['late_for']) or '-'} | {'; '.join(o['not_comparable_because']) or '-'} |")
    s = res["split_award"]
    if s:
        L += ["", f"**Split award:** {', '.join(s['suppliers'])} at {c} {s['landed_cost']:,.2f}"
              + (f", {s['saving_vs_single_award']:,.2f} below the single award" if s["saving_vs_single_award"] is not None else "") + f"; {s['note']}."]
    issues = [f"{o['supplier']}: {i}" for o in res["suppliers"] for i in o["issues"]]
    if issues:
        L += ["", "**Check:** " + "; ".join(issues)]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rfq")
    ap.add_argument("quotes")
    ap.add_argument("--fx", required=True, help="JSON of rates to the base currency, e.g. {\"INR\": 1, \"USD\": 83}")
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--policy", default=str(Path(__file__).resolve().parent.parent / "assets" / "sourcing_policy.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        policy = json.loads(Path(a.policy).read_text())
        fx = {k.upper(): float(v) for k, v in json.loads(Path(a.fx).read_text()).get("rates", {}).items()}
        res = compare(read(a.rfq, ["item_id", "qty", "unit"]),
                      read(a.quotes, ["supplier", "item_id", "unit_price"]), fx, policy, parse_date(a.as_of, "--as-of"))
    except (InputError, OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0 if res["recommendation"] else 1


if __name__ == "__main__":
    sys.exit(main())
