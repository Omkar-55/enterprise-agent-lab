"""Stock, demand and the replenishment maths for one regional warehouse.

For each product: average daily demand and its spread from the last 28 days,
safety stock for a chosen service level, a reorder point, and an order
quantity rounded to case packs and the supplier's minimum, capped by shelf
life and storage. Unusual spikes (a promotion, a one-off bulk order) are
found and, by default, left out of the forecast.

Everything is invented and generated with a fixed seed.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

REVIEW_DAYS = 7  # we order dry goods once a week
FRESH_REVIEW_DAYS = 1  # and fresh goods (shelf life a week or less) every day
Z = {90: 1.28, 95: 1.645, 98: 2.054, 99: 2.326}
EXCESS_DAYS = 60
PO_APPROVAL_LIMIT = 2_50_000  # a supplier order above this needs the category manager


@dataclass
class Sku:
    id: str
    name: str
    supplier: str
    unit_cost: int
    case_pack: int
    moq: int  # units
    lead_days: float
    lead_sd: float
    on_hand: int
    on_order: int
    shelf_days: int | None  # None = doesn't expire
    max_units: int  # storage space
    history: list[int] = field(default_factory=list)  # last 28 days, oldest first


def _history(rng: random.Random, base: float, noise: float, spike: tuple[int, float] | None = None,
             trend: float = 0.0) -> list[int]:
    out = []
    for d in range(28):
        weekly = 1.15 if d % 7 in (5, 6) else 0.95
        v = base * weekly * (1 + trend * d / 28) + rng.gauss(0, noise)
        if spike and d >= spike[0]:
            v *= spike[1]
        out.append(max(0, round(v)))
    return out


def catalog() -> dict[str, Sku]:
    rng = random.Random(11)
    rows = [
        Sku("ATTA5", "Whole wheat atta 5 kg", "Golden Mills", 245, 4, 200, 4, 1, 620, 0, 180, 4000,
            _history(rng, 95, 12)),
        Sku("RICE10", "Sona masoori rice 10 kg", "Golden Mills", 610, 2, 100, 4, 1, 210, 120, 365, 1500,
            _history(rng, 40, 6)),
        Sku("OIL1", "Sunflower oil 1 L", "Sunrise Oils", 142, 12, 600, 6, 2, 900, 0, 270, 6000,
            _history(rng, 140, 18)),
        Sku("GHEE1", "Cow ghee 1 L", "Nandi Dairy", 560, 12, 120, 5, 1, 160, 0, 180, 1200,
            _history(rng, 18, 3, spike=(21, 3.2))),  # festival promo in the last week
        Sku("MILK", "Toned milk 1 L", "Nandi Dairy", 54, 12, 480, 1, 0.2, 420, 0, 3, 2000,
            _history(rng, 380, 35)),
        Sku("CURD", "Curd 400 g", "Nandi Dairy", 38, 24, 240, 1, 0.2, 150, 0, 7, 1500,
            _history(rng, 160, 20)),
        Sku("TEA250", "Assam tea 250 g", "Hill Leaf", 128, 24, 480, 10, 3, 300, 0, 365, 5000,
            _history(rng, 48, 8)),
        Sku("COFFEE", "Filter coffee 500 g", "Hill Leaf", 290, 12, 240, 10, 3, 2400, 0, 270, 3000,
            _history(rng, 22, 4)),  # far too much stock
        Sku("SOAP4", "Bath soap, pack of 4", "Clearwave", 168, 36, 360, 7, 2, 380, 360, None, 5000,
            _history(rng, 70, 10, trend=0.25)),
        Sku("DETG2", "Detergent powder 2 kg", "Clearwave", 215, 8, 160, 7, 2, 95, 0, None, 2500,
            _history(rng, 38, 6)),
        Sku("BISC", "Glucose biscuits 800 g", "Crispbake", 92, 24, 960, 5, 1, 1100, 0, 120, 8000,
            _history(rng, 210, 25)),
        Sku("NOOD", "Instant noodles, 12-pack", "Crispbake", 168, 12, 240, 5, 1, 30, 0, 240, 3000,
            _history(rng, 55, 9)),
    ]
    return {s.id: s for s in rows}


def spike(s: Sku) -> tuple[bool, float, float]:
    """(spike found, baseline daily demand, recent daily demand). Spike = last 7 days far above the 21 before."""
    base, recent = s.history[:21], s.history[21:]
    mean = sum(base) / len(base)
    sd = (sum((x - mean) ** 2 for x in base) / (len(base) - 1)) ** 0.5
    r = sum(recent) / len(recent)
    return r > mean + 3 * sd / math.sqrt(len(recent)) and r > 1.5 * mean, mean, r


@dataclass
class Plan:
    sku: str
    demand: float
    sd: float
    safety: int
    reorder_point: int
    position: int
    cover_days: float
    order: int
    value: int
    flags: list[str]


def plan(s: Sku, service_level: int, include_spike: bool = False) -> Plan:
    flags: list[str] = []
    found, base_mean, recent = spike(s)
    hist = s.history if (include_spike or not found) else s.history[:21]
    d = sum(hist) / len(hist)
    sd = (sum((x - d) ** 2 for x in hist) / (len(hist) - 1)) ** 0.5
    if found:
        flags.append(f"Spike: last 7 days averaged {recent:.0f}/day vs {base_mean:.0f} before "
                     + ("(included in the forecast)" if include_spike else "(left out of the forecast)"))
    z = Z[service_level]
    safety = math.ceil(z * math.sqrt(s.lead_days * sd ** 2 + d ** 2 * s.lead_sd ** 2))
    rop = math.ceil(d * s.lead_days + safety)
    position = s.on_hand + s.on_order
    cover = s.on_hand / d if d else 999.0
    review = FRESH_REVIEW_DAYS if s.shelf_days is not None and s.shelf_days <= 7 else REVIEW_DAYS
    target = rop + d * review
    need = max(0.0, target - position)
    order = 0
    if need > 0:
        order = max(s.moq, math.ceil(need / s.case_pack) * s.case_pack)
        if order > need * 1.5 and order == s.moq:
            flags.append(f"Supplier minimum of {s.moq} is more than we need ({math.ceil(need)})")
    if s.shelf_days is not None and order:
        sellable = math.floor(d * s.shelf_days - s.on_hand)
        if order > sellable:
            capped = max(0, (sellable // s.case_pack) * s.case_pack)
            flags.append(f"Shelf life of {s.shelf_days} days caps the order at {capped}")
            order = capped
    space = s.max_units - s.on_hand - s.on_order
    if order > space:
        capped = max(0, (space // s.case_pack) * s.case_pack)
        flags.append(f"Storage space caps the order at {capped}")
        order = capped
    if cover < s.lead_days:
        flags.append(f"Stockout risk: {cover:.1f} days of stock, delivery takes {s.lead_days:g}")
    if cover > EXCESS_DAYS:
        flags.append(f"Excess: {cover:.0f} days of stock on hand")
    return Plan(s.id, round(d, 1), round(sd, 1), safety, rop, position, round(cover, 1), order,
                order * s.unit_cost, flags)


def inr(x: float) -> str:
    s = str(int(round(x)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])
