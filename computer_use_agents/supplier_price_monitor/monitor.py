"""Price and stock checks against the contract, in plain code.

The agent only reads catalogs and reports what each page shows. Everything here is deterministic:
picking the price break for the usual order quantity, the tolerance test, stock and lead-time checks,
the switch test against an alternate supplier, and the change since the last run.

Every reported listing is first checked against the page it came from (`verify`). A value that is not on
that page is a data gap, not a finding: the run is marked incomplete and no supplier email is drafted.
"""

from __future__ import annotations

import csv
import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Status = Literal["available", "out_of_stock", "discontinued", "not_listed"]
_MONEY = re.compile(r"₹\s?([\d,]+(?:\.\d{1,2})?)")


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("₹", "").replace("Rs.", "").replace(",", "").strip()
    return float(s)


class Tier(BaseModel):
    min_qty: int = Field(ge=1)
    price: float = Field(gt=0)

    @field_validator("price", mode="before")
    @classmethod
    def _price(cls, v):
        return _num(v)

    @field_validator("min_qty", mode="before")
    @classmethod
    def _qty(cls, v):
        return int(str(v).replace("+", "").replace(",", "").split("-")[0].strip())


class Listing(BaseModel):
    item_code: str
    supplier: str
    url: str
    status: Status
    price_tiers: list[Tier] = []
    stock: int = 0
    lead_days: int | None = None
    replacement: str | None = None
    note: str = ""

    @field_validator("stock", mode="before")
    @classmethod
    def _stock(cls, v):
        if v in (None, ""):
            return 0
        return int(str(v).replace(",", "").strip())

    def price_for(self, qty: int) -> float | None:
        """Unit price at a quantity: the highest break whose minimum the quantity reaches."""
        best = None
        for t in sorted(self.price_tiers, key=lambda t: t.min_qty):
            if qty >= t.min_qty:
                best = t.price
        return best


@dataclass
class ContractLine:
    item_code: str
    description: str
    supplier: str
    supplier_sku: str
    mfr_part: str
    contract_price: float
    order_qty: int
    annual_qty: int
    max_lead_days: int
    tolerance_pct: float
    contract_ref: str
    alt_supplier: str = ""
    alt_sku: str = ""


def load_contract(path: Path) -> list[ContractLine]:
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append(ContractLine(
            item_code=r["item_code"], description=r["description"], supplier=r["supplier"], supplier_sku=r["supplier_sku"],
            mfr_part=r["mfr_part"], contract_price=float(r["contract_price"]), order_qty=int(r["order_qty"]),
            annual_qty=int(r["annual_qty"]), max_lead_days=int(r["max_lead_days"]), tolerance_pct=float(r["tolerance_pct"]),
            contract_ref=r["contract_ref"], alt_supplier=r.get("alt_supplier") or "", alt_sku=r.get("alt_sku") or "",
        ))
    return out


def page_text(raw_html: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text))


def verify(listing: Listing, sku: str, text: str) -> list[str]:
    """Check the reported values against the text of the page they were reported from."""
    low = text.lower()
    problems = []
    if listing.status == "not_listed":
        # The search page echoes the query, so the SKU itself may be on it; the "no products" message is the evidence.
        if "no products" not in low:
            problems.append(f"reported {sku} as not listed, but the page does not say so")
        return problems
    if sku.lower() not in low:
        return [f"{sku} does not appear on {listing.url}"]
    if listing.status == "discontinued":
        if "discontinued" not in low:
            problems.append(f"reported {sku} as discontinued, but the page does not say so")
        return problems
    shown = {_num(m) for m in _MONEY.findall(text)}
    for t in listing.price_tiers:
        if t.price not in shown:
            problems.append(f"price {t.price:,.2f} for {sku} is not shown on the page")
    if not listing.price_tiers:
        problems.append(f"no price reported for {sku}")
    if listing.status == "out_of_stock" and "out of stock" not in low:
        problems.append(f"reported {sku} out of stock, but the page does not say so")
    if listing.stock and f"{listing.stock:,}" not in text and str(listing.stock) not in text:
        problems.append(f"stock {listing.stock} for {sku} is not shown on the page")
    if listing.lead_days is not None and not re.search(rf"\b{listing.lead_days}\s+(working\s+)?days", text):
        problems.append(f"lead time {listing.lead_days} days for {sku} is not shown on the page")
    return problems


@dataclass
class Finding:
    item_code: str
    kind: str          # breach, watch, below_contract, stock, lead_time, discontinued, not_listed, switch, data_gap, ok
    severity: str      # act, watch, info, gap
    detail: str
    supplier: str
    annual_impact: float = 0.0


@dataclass
class Result:
    findings: list[Finding] = field(default_factory=list)
    prices: dict[str, dict] = field(default_factory=dict)  # item_code -> what was compared

    def of(self, *kinds: str) -> list[Finding]:
        return [f for f in self.findings if f.kind in kinds]

    @property
    def gaps(self) -> list[Finding]:
        return self.of("data_gap")


def analyse(contract: list[ContractLine], listings: dict[tuple[str, str], Listing], verified: dict[tuple[str, str], list[str]],
            switch_margin_pct: float = 3.0) -> Result:
    """listings and verified are keyed by (supplier, sku)."""
    res = Result()
    add = res.findings.append
    for c in contract:
        key = (c.supplier, c.supplier_sku)
        lst = listings.get(key)
        problems = verified.get(key, [])
        if lst is None:
            add(Finding(c.item_code, "data_gap", "gap", f"{c.supplier_sku} was not checked", c.supplier))
            continue
        if problems:
            add(Finding(c.item_code, "data_gap", "gap", "; ".join(problems), c.supplier))
            continue
        price = lst.price_for(c.order_qty)
        res.prices[c.item_code] = {"supplier": c.supplier, "sku": c.supplier_sku, "contract": c.contract_price,
                                   "price": price, "stock": lst.stock, "lead_days": lst.lead_days, "status": lst.status}
        if lst.status == "not_listed":
            add(Finding(c.item_code, "not_listed", "act", f"{c.supplier_sku} is no longer listed; contract {c.contract_ref} still covers it", c.supplier))
            continue
        if lst.status == "discontinued":
            repl = f"; the supplier points to {lst.replacement}" if lst.replacement else ""
            add(Finding(c.item_code, "discontinued", "act", f"{c.supplier_sku} is discontinued{repl}", c.supplier))
            continue
        before = len(res.findings)
        if price is not None:
            limit = c.contract_price * (1 + c.tolerance_pct / 100)
            pct = (price - c.contract_price) / c.contract_price * 100
            impact = (price - c.contract_price) * c.annual_qty
            if price > limit:
                add(Finding(c.item_code, "breach", "act", f"{price:,.2f} at {c.order_qty}+ vs contract {c.contract_price:,.2f} "
                            f"({pct:+.1f}%, tolerance {c.tolerance_pct:g}%)", c.supplier, impact))
            elif price > c.contract_price:
                add(Finding(c.item_code, "watch", "watch", f"{price:,.2f} vs contract {c.contract_price:,.2f} ({pct:+.1f}%, inside "
                            f"the {c.tolerance_pct:g}% tolerance)", c.supplier, impact))
            elif price < c.contract_price:
                add(Finding(c.item_code, "below_contract", "info", f"listed at {price:,.2f}, under the contract {c.contract_price:,.2f}; "
                            "check invoices aren't billed at the higher contract price", c.supplier, impact))
        if lst.stock < c.order_qty:
            have = "out of stock" if lst.stock == 0 else f"only {lst.stock} in stock"
            add(Finding(c.item_code, "stock", "act", f"{have}; usual order is {c.order_qty}", c.supplier))
        if lst.lead_days is not None and lst.lead_days > c.max_lead_days:
            add(Finding(c.item_code, "lead_time", "act", f"dispatch {lst.lead_days} days vs {c.max_lead_days} agreed", c.supplier))
        if len(res.findings) == before:
            add(Finding(c.item_code, "ok", "info", f"{price:,.2f}, {lst.stock:,} in stock, {lst.lead_days} days", c.supplier))

    # Switch test: an alternate supplier that is verified, can supply, and is clearly cheaper.
    for c in contract:
        if not c.alt_supplier:
            continue
        alt = listings.get((c.alt_supplier, c.alt_sku))
        if alt is None or verified.get((c.alt_supplier, c.alt_sku)):
            add(Finding(c.item_code, "data_gap", "gap", f"alternate {c.alt_sku} at {c.alt_supplier} was not checked or not verified", c.alt_supplier))
            continue
        alt_price = alt.price_for(c.order_qty)
        if alt.status != "available" or alt_price is None or alt.stock < c.order_qty or (alt.lead_days or 0) > c.max_lead_days:
            continue
        current = res.prices.get(c.item_code, {}).get("price") or c.contract_price
        if alt_price <= min(current, c.contract_price) * (1 - switch_margin_pct / 100):
            add(Finding(c.item_code, "switch", "act", f"{c.alt_supplier} {c.alt_sku} (same part {c.mfr_part}) at {alt_price:,.2f} "
                        f"vs {current:,.2f} now; {alt.stock:,} in stock", c.alt_supplier, (alt_price - current) * c.annual_qty))
    return res


def changes(prices: dict[str, dict], previous: dict[str, dict]) -> dict[str, str]:
    """Plain-language change per item since the last run's prices."""
    out = {}
    for code, now in prices.items():
        was = previous.get(code)
        if not was:
            out[code] = "first check"
            continue
        bits = []
        if was.get("price") != now.get("price") and now.get("price") is not None and was.get("price") is not None:
            bits.append(f"price {was['price']:,.2f} to {now['price']:,.2f}")
        if was.get("status") != now.get("status"):
            bits.append(f"{was.get('status')} to {now.get('status')}")
        if was.get("stock") != now.get("stock"):
            bits.append(f"stock {was.get('stock'):,} to {now.get('stock'):,}")
        out[code] = "; ".join(bits) or "no change"
    return out
