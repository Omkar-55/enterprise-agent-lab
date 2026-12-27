"""Refund policy as code. The model never decides eligibility or amounts.

`evaluate()` returns every check with a pass/warn/fail result and a plain
reason, and a recommended resolution. The approval card shows all of it, so a
support lead can see *why* before pressing Approve.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from store import TODAY, Order

RETURN_WINDOW_DAYS = 10
NON_RETURNABLE = {"personal_care"}  # unless damaged or wrong item
APPROVER_LIMIT = 10_000.0  # a support lead can approve up to this; above goes to finance
AUTO_APPROVE_LIMIT = 1_000.0  # shown as a note; this demo still asks a person every time
FRAUD_REFUNDS_90D = 3

ISSUES = {
    "damaged": "Arrived damaged",
    "not_delivered": "Not delivered / lost",
    "wrong_item": "Wrong item or variant",
    "quality": "Quality not as described",
    "changed_mind": "Changed mind",
    "other": "Other",
}
RESOLUTIONS = {
    "full_refund": "Full refund",
    "partial_refund": "Partial refund",
    "replacement": "Replacement",
    "reject": "Reject",
}


@dataclass
class Check:
    name: str
    result: str  # pass | warn | fail
    detail: str


@dataclass
class Assessment:
    checks: list[Check] = field(default_factory=list)
    resolution: str = "full_refund"
    amount: float = 0.0
    refundable_max: float = 0.0
    needs_finance: bool = False
    risk_flag: bool = False
    rationale: str = ""

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.result == "fail"]


def evaluate(order: Order, issue: str, affected_value: float | None = None) -> Assessment:
    a = Assessment(refundable_max=order.total)
    fault_of_seller = issue in {"damaged", "not_delivered", "wrong_item"}

    # 1. Delivery state
    if issue == "not_delivered":
        if order.delivery_status == "lost_in_transit":
            a.checks.append(Check("Courier status", "pass", "Courier has marked the parcel lost in transit."))
        elif order.delivery_status == "in_transit":
            days = (TODAY - order.ordered_on).days
            a.checks.append(Check("Courier status", "warn" if days < 10 else "pass",
                                  f"Still in transit after {days} days."))
        else:
            a.checks.append(Check("Courier status", "fail",
                                  f"Courier shows delivered on {order.delivered_on:%d %b}. Needs a proof-of-delivery check."))
    else:
        ok = order.delivery_status == "delivered"
        a.checks.append(Check("Courier status", "pass" if ok else "warn",
                              f"Delivered on {order.delivered_on:%d %b}." if ok else "Not delivered yet."))

    # 2. Return window
    if order.delivered_on and issue != "not_delivered":
        days = (TODAY - order.delivered_on).days
        inside = days <= RETURN_WINDOW_DAYS
        a.checks.append(Check("Return window", "pass" if inside else ("warn" if fault_of_seller else "fail"),
                              f"{days} days since delivery; window is {RETURN_WINDOW_DAYS} days."
                              + ("" if inside or not fault_of_seller else " Seller fault, so we can still help.")))

    # 3. Category eligibility
    blocked = [i.name for i in order.items if i.category in NON_RETURNABLE]
    if blocked:
        a.checks.append(Check("Item eligibility", "pass" if fault_of_seller else "fail",
                              f"{', '.join(blocked)} is non-returnable"
                              + (", but the issue is our fault." if fault_of_seller else ".")))
    else:
        a.checks.append(Check("Item eligibility", "pass", "All items are returnable."))

    # 4. Abuse signal
    if order.refunds_last_90_days >= FRAUD_REFUNDS_90D:
        a.risk_flag = True
        a.checks.append(Check("Refund history", "warn",
                              f"{order.refunds_last_90_days} refunds in the last 90 days. Ask for photos before approving."))
    else:
        a.checks.append(Check("Refund history", "pass", f"{order.refunds_last_90_days} refunds in the last 90 days."))

    # Recommendation
    if issue == "not_delivered" and order.delivery_status == "lost_in_transit":
        a.resolution, a.amount = "full_refund", order.total
        a.rationale = "Lost in transit: refund everything including shipping."
    elif any(c.result == "fail" for c in a.checks):
        a.resolution, a.amount = "reject", 0.0
        a.rationale = "Fails policy: " + "; ".join(c.name.lower() for c in a.failed) + "."
    elif issue == "damaged" and affected_value:
        a.resolution, a.amount = "partial_refund", min(affected_value, order.total)
        a.rationale = "Refund the damaged pieces only; the rest of the order is fine."
    elif issue in {"damaged", "wrong_item"}:
        a.resolution, a.amount = "replacement", 0.0
        a.rationale = "Replace the item; customer keeps the order intact."
    elif issue == "quality":
        a.resolution, a.amount = "full_refund", order.total - order.shipping_fee
        a.rationale = "Inside the return window: refund on pickup, shipping not refunded."
    else:
        a.resolution, a.amount = "full_refund", order.total - order.shipping_fee
        a.rationale = "Eligible return."
    a.needs_finance = a.amount > APPROVER_LIMIT
    if a.needs_finance:
        a.rationale += f" Amount is above the ₹{APPROVER_LIMIT:,.0f} support-lead limit, so finance must approve."
    return a


def validate_decision(order: Order, resolution: str, amount: float, note: str, assessment: Assessment) -> list[str]:
    """Server-side re-check of whatever the browser sent. Never trust the client."""
    problems: list[str] = []
    if resolution not in RESOLUTIONS:
        problems.append("Pick a resolution.")
    if resolution in {"full_refund", "partial_refund"}:
        if amount <= 0:
            problems.append("Refund amount must be more than zero.")
        if amount > order.total:
            problems.append(f"Refund can't exceed the order total of ₹{order.total:,.0f}.")
        if amount > APPROVER_LIMIT:
            problems.append(f"₹{amount:,.0f} is above your ₹{APPROVER_LIMIT:,.0f} limit. Use Escalate to finance.")
    overriding = resolution != assessment.resolution or (
        resolution in {"full_refund", "partial_refund"} and abs(amount - assessment.amount) > 0.5)
    if overriding and len(note.strip()) < 10:
        problems.append("You changed the recommendation, so add a short internal note explaining why (10+ characters).")
    return problems
