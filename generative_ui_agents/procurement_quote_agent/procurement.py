"""Request for quotation, vendor quotes, and the procurement rules that judge them.

Vendors quote the same thing in different shapes: per unit or total, with or
without GST, in rupees or dollars, with different payment terms and
warranties. This module turns each quote into a landed, like-for-like cost,
checks it against the RFQ and the vendor master, and scores it.

Everything here is invented: the RFQ, the vendors and their quotes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

TODAY = date(2026, 12, 29)

RFQ = {
    "id": "RFQ-2026-118",
    "title": "50 laptops for the new Pune support team",
    "qty": 50,
    "min_ram_gb": 16,
    "min_warranty_years": 3,
    "need_by": date(2027, 1, 25),
    "budget_inr": 50_00_000,
}

GST = 0.18
USD_INR = 84.0  # fixed for the demo; a real system reads the treasury rate for the quote date
COST_OF_CAPITAL = 0.12  # yearly; paying early costs money, paying late saves it
EXTENDED_WARRANTY_PER_YEAR = 2_400  # per unit, to top a short warranty up to the RFQ's
CFO_THRESHOLD = 40_00_000  # awards above this need the CFO as well as the department head
MIN_COMPLIANT_QUOTES = 3

VENDORS = {
    "nimbus": {"name": "Nimbus Systems", "approved": True, "rating": 4.4, "kyc_valid_until": date(2027, 6, 30)},
    "orbit": {"name": "Orbit IT Solutions", "approved": True, "rating": 3.9, "kyc_valid_until": date(2027, 3, 31)},
    "keystone": {"name": "Keystone Computers", "approved": True, "rating": 4.1, "kyc_valid_until": date(2026, 12, 15)},
    "vertex": {"name": "Vertex Global Trading", "approved": False, "rating": 0.0, "kyc_valid_until": None},
    "lumen": {"name": "Lumen Devices", "approved": True, "rating": 4.6, "kyc_valid_until": date(2027, 9, 30)},
}

# Quotes as they arrive: free text from emails and PDFs.
QUOTES = {
    "nimbus": (
        "Dear team, for RFQ-2026-118 we quote 50 x ProBook 14 (16 GB RAM, 512 GB SSD) at Rs 78,500 per unit "
        "excluding GST. Warranty 3 years onsite. Delivery 12 days from PO. Payment 30 days from invoice. "
        "Quote valid till 15 Jan 2027."
    ),
    "orbit": (
        "Orbit IT quote for RFQ-2026-118: Latitude 5450, 16GB, 512GB. Total for 50 units: INR 46,61,000 "
        "inclusive of GST. Warranty: 1 year. Delivery in 7 days. 50% advance, balance on delivery. "
        "Validity 31 Jan 2027."
    ),
    "keystone": (
        "Keystone Computers. ThinkPad E14, 16 GB RAM. Unit price Rs 74,900 + GST. 3 yr warranty. "
        "Lead time 21 days. Net 45. Valid until 10 Jan 2027."
    ),
    "vertex": (
        "We can supply 50 laptops, 8GB RAM upgradeable, USD 690 per unit excl. taxes, 3 years warranty, "
        "delivery 30 days, 100% advance. Offer valid 7 days."
    ),
    "lumen": (
        "Lumen Devices for RFQ-2026-118: Zenbook Pro 14, 32 GB RAM, 1 TB SSD, Rs 89,000 per unit plus GST, "
        "warranty 3 years with accidental damage, delivery 10 days, payment 60 days from invoice. "
        "Valid till 20 Jan 2027."
    ),
}


@dataclass
class Quote:
    """What a quote says, before any arithmetic. None means the quote didn't say."""
    vendor: str
    unit_price: float | None = None
    total_price: float | None = None
    currency: str = "INR"
    gst_included: bool | None = None
    ram_gb: int | None = None
    warranty_years: int | None = None
    delivery_days: int | None = None
    advance_pct: int | None = None  # share paid before delivery
    credit_days: int | None = None  # days after invoice for the rest
    valid_until: date | None = None
    source: str = "rules"
    dropped: list[str] = field(default_factory=list)  # fields thrown out by the grounding check


@dataclass
class Evaluation:
    vendor: str
    landed_inr: float | None  # incl. GST, converted, warranty topped up, payment terms priced in
    unit_inr: float | None
    checks: list[tuple[str, str, str]]  # (check, "pass"|"fail"|"missing", detail)
    score: float = 0.0
    rank: int | None = None

    @property
    def compliant(self) -> bool:
        return all(state == "pass" for _, state, _ in self.checks)


def landed_cost(q: Quote) -> tuple[float | None, float | None, list[str]]:
    """(total landed INR, per unit, steps) on a like-for-like basis."""
    qty = RFQ["qty"]
    steps = []
    if q.unit_price is None and q.total_price is None:
        return None, None, ["No price found"]
    total = q.total_price if q.total_price is not None else q.unit_price * qty
    shown = inr(total) if q.currency == "INR" else f"USD {total:,.0f}"
    steps.append(f"Quoted {'total' if q.total_price is not None else f'{qty} × unit price'}: {shown}")
    if q.currency == "USD":
        total *= USD_INR
        steps.append(f"× {USD_INR} INR/USD")
    if q.gst_included is False or q.gst_included is None:
        total *= 1 + GST
        steps.append(f"+ {GST:.0%} GST" + (" (quote didn't say; assumed excluded)" if q.gst_included is None else ""))
    if q.warranty_years is not None and q.warranty_years < RFQ["min_warranty_years"]:
        top_up = (RFQ["min_warranty_years"] - q.warranty_years) * EXTENDED_WARRANTY_PER_YEAR * qty
        total += top_up
        steps.append(f"+ {inr(top_up)} to extend warranty to {RFQ['min_warranty_years']} years")
    # Price the payment terms: money paid earlier costs interest; credit saves it.
    adv = (q.advance_pct or 0) / 100
    days = (q.credit_days or 0)
    early = adv * total * COST_OF_CAPITAL * (q.delivery_days or 0) / 365
    late = (1 - adv) * total * COST_OF_CAPITAL * days / 365
    adj = round(early - late)
    if adj:
        total += adj
        steps.append(f"{'+' if adj > 0 else '−'} {inr(abs(adj))} for payment terms at {COST_OF_CAPITAL:.0%} a year")
    return round(total), round(total / qty), steps


def evaluate(q: Quote) -> Evaluation:
    v = VENDORS[q.vendor]
    landed, unit, _ = landed_cost(q)
    checks: list[tuple[str, str, str]] = []

    def add(name: str, value, ok: bool, detail: str) -> None:
        checks.append((name, "missing" if value is None else ("pass" if ok else "fail"), detail))

    add("Approved vendor", True, v["approved"], "On the approved list" if v["approved"] else "Not on the approved list")
    kyc = v["kyc_valid_until"]
    add("Vendor documents current", kyc, bool(kyc and kyc >= TODAY),
        f"Valid until {kyc:%d %b %Y}" if kyc else "No documents on file")
    add("RAM", q.ram_gb, (q.ram_gb or 0) >= RFQ["min_ram_gb"],
        f"{q.ram_gb} GB (need {RFQ['min_ram_gb']})" if q.ram_gb else "Quote doesn't say")
    # A short warranty isn't disqualifying: the extension is bought and priced into the landed cost.
    wy = q.warranty_years
    add("Warranty", wy, wy is not None,
        ("Quote doesn't say" if wy is None else f"{wy} yr" if wy >= RFQ["min_warranty_years"]
         else f"{wy} yr; extension to {RFQ['min_warranty_years']} yr is added to the price"))
    arrival = TODAY + timedelta(days=q.delivery_days) if q.delivery_days is not None else None
    add("Delivery by need date", q.delivery_days, bool(arrival and arrival <= RFQ["need_by"]),
        f"About {arrival:%d %b} (need by {RFQ['need_by']:%d %b})" if arrival else "Quote doesn't say")
    add("Quote still valid", q.valid_until, bool(q.valid_until and q.valid_until >= TODAY),
        f"Until {q.valid_until:%d %b %Y}" if q.valid_until else "No validity date")
    return Evaluation(q.vendor, landed, unit, checks)


DEFAULT_WEIGHTS = {"price": 50, "delivery": 20, "warranty": 10, "rating": 20}


def score(evals: list[Evaluation], quotes: dict[str, Quote], weights: dict[str, float]) -> list[Evaluation]:
    """Weighted score out of 100 for compliant quotes; non-compliant ones score 0 and rank last."""
    w = {k: max(0.0, float(weights.get(k, 0))) for k in DEFAULT_WEIGHTS}
    total_w = sum(w.values()) or 1.0
    ok = [e for e in evals if e.compliant]
    if ok:
        cheapest = min(e.landed_inr for e in ok)
        fastest = min(quotes[e.vendor].delivery_days for e in ok)
        for e in ok:
            q = quotes[e.vendor]
            parts = {
                "price": cheapest / e.landed_inr,
                "delivery": fastest / max(q.delivery_days, 1),
                "warranty": min(q.warranty_years / RFQ["min_warranty_years"], 1.0),
                "rating": VENDORS[e.vendor]["rating"] / 5,
            }
            e.score = round(100 * sum(w[k] * parts[k] for k in w) / total_w, 1)
    for e in evals:
        if not e.compliant:
            e.score = 0.0
    ranked = sorted(evals, key=lambda e: (not e.compliant, -e.score, e.landed_inr or 1e18))
    for i, e in enumerate(ranked, 1):
        e.rank = i
    return ranked


def award_rules(ranked: list[Evaluation], chosen: str, justification: str) -> tuple[list[str], list[str]]:
    """(problems that block the award, approvers needed)."""
    problems: list[str] = []
    by_vendor = {e.vendor: e for e in ranked}
    e = by_vendor.get(chosen)
    if e is None:
        return ["Pick a vendor."], []
    if not e.compliant:
        failed = ", ".join(n for n, s, _ in e.checks if s != "pass")
        problems.append(f"{VENDORS[chosen]['name']} doesn't meet the RFQ ({failed}).")
    compliant = [x for x in ranked if x.compliant]
    needs_reason = []
    if len(compliant) < MIN_COMPLIANT_QUOTES:
        needs_reason.append(f"only {len(compliant)} compliant quotes (policy asks for {MIN_COMPLIANT_QUOTES})")
    if compliant and chosen != compliant[0].vendor:
        needs_reason.append(f"not the top-scored vendor ({VENDORS[compliant[0].vendor]['name']})")
    if needs_reason and len(justification.strip()) < 30:
        problems.append("Write a justification of at least 30 characters: " + "; ".join(needs_reason) + ".")
    approvers = ["Department head"]
    if e.landed_inr and e.landed_inr > CFO_THRESHOLD:
        approvers.append("CFO")
    if e.landed_inr and e.landed_inr > RFQ["budget_inr"]:
        problems.append(f"Landed cost {inr(e.landed_inr)} is over the {inr(RFQ['budget_inr'])} budget.")
    return problems, approvers


def inr(x: float | None) -> str:
    """Indian digit grouping: 4661000 -> ₹46,61,000."""
    if x is None:
        return "–"
    s = f"{round(x):d}"
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail]) if groups else "₹" + tail
