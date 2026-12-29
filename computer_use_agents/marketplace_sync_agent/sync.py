"""Compare each marketplace listing with the ERP export and decide what to change. Plain code, no model.

Rules (the pricing team's, in one place):
- the ERP export is the source of truth for price, stock and whether a product is still sold;
- a price below the product's floor is treated as a data error: that product is held, nothing is changed;
- a price change of more than 15%, and taking a product off sale, need a person's approval;
- a listing the ERP doesn't know is left as it is and flagged; products are never created or deleted here.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).parent
APPROVAL_OVER = Decimal("0.15")


@dataclass
class Listing:
    portal: str
    sku: str
    title: str
    price: str
    stock: str
    status: str = ""


@dataclass
class Change:
    portal: str
    sku: str
    decision: str                     # update | hold | flag | in sync
    why: str
    target: dict = field(default_factory=dict)   # what the portal's fields must hold afterwards, in its own format
    before: dict = field(default_factory=dict)
    needs_approval: bool = False
    outcome: str = "pending"


def money(text) -> Decimal | None:
    try:
        return Decimal(str(text).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None


def load_erp(path: Path = HERE / "erp_export.csv") -> dict[str, dict]:
    with path.open() as f:
        return {r["sku"]: r for r in csv.DictReader(f)}


def _fmt(portal: str, price: Decimal) -> str:
    return f"{price:.2f}" if portal == "bazaarly" else str(int(price))


def plan(listings: list[Listing], erp: dict[str, dict]) -> tuple[list[Change], list[str]]:
    changes, notes = [], []
    for li in listings:
        e = erp.get(li.sku)
        before = {"price": li.price, "stock": li.stock, **({"status": li.status} if li.portal == "kartio" else {})}
        if e is None:
            changes.append(Change(li.portal, li.sku, "flag", "not in the ERP export: left as it is for the catalogue team", before=before))
            continue
        price, floor, now = money(e["price"]), money(e["floor_price"]), money(li.price)
        if e["status"] == "discontinued":
            target = {"price": _fmt(li.portal, now), "stock": "0", **({"status": "Inactive"} if li.portal == "kartio" else {})}
            why, approve = "discontinued in the ERP: take it off sale", True
        elif price is None or floor is None or price < floor:
            changes.append(Change(li.portal, li.sku, "hold", f"ERP price ₹{price:,.0f} is below the floor ₹{floor:,.0f}, "
                                  "probably a data error: nothing changed", before=before))
            continue
        else:
            target = {"price": _fmt(li.portal, price), "stock": str(int(e["stock"])), **({"status": "Active"} if li.portal == "kartio" else {})}
            moved = abs(price - now) / now if now else Decimal(1)
            approve = moved > APPROVAL_OVER
            parts = []
            if money(target["price"]) != now:
                parts.append(f"price ₹{now:,.0f} to ₹{price:,.0f} ({(price - now) / now:+.0%})")
            if target["stock"] != str(li.stock):
                parts.append(f"stock {li.stock} to {target['stock']}")
            if li.portal == "kartio" and li.status != "Active":
                parts.append("set Active")
            why = "; ".join(parts)
        same = {k: v for k, v in target.items() if (money(v) == money(before[k]) if k == "price" else str(v) == str(before[k]))}
        if len(same) == len(target):
            changes.append(Change(li.portal, li.sku, "in sync", "matches the ERP", target, before))
        else:
            changes.append(Change(li.portal, li.sku, "update", why, target, before, needs_approval=approve))
    listed = {li.sku for li in listings}
    for portal in ("bazaarly", "kartio"):
        mine = {li.sku for li in listings if li.portal == portal}
        for sku, e in erp.items():
            if sku not in mine and e["status"] == "active" and listed:
                notes.append(f"{portal}: {sku} ({e['title']}) is sold in the ERP but not listed; listing it is a catalogue decision")
    return changes, notes


def matches(portal: str, live: dict, target: dict) -> bool:
    return all((money(live.get(k)) == money(v)) if k == "price" else str(live.get(k)) == str(v) for k, v in target.items())


def as_dicts(items) -> list[dict]:
    return [asdict(i) for i in items]
