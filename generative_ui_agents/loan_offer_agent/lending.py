"""Loan products and the maths. All figures on screen come from here.

Products belong to a fictional bank. Eligibility uses a fixed obligation to
income ratio (FOIR): total EMIs may not exceed 50% of monthly income.
"""

from __future__ import annotations

from dataclasses import dataclass

FOIR_LIMIT = 0.50
MIN_AMOUNT = 50_000
COOLING_OFF_DAYS = 3


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    annual_rate: float  # percent
    fee_pct: float  # processing fee, percent of amount
    fee_min: float
    fee_max: float
    min_tenure: int
    max_tenure: int
    max_amount: float
    needs: str = ""  # "salary_account" | "home_loan" | ""

    def fee(self, amount: float) -> float:
        return round(min(max(amount * self.fee_pct / 100, self.fee_min), self.fee_max))


PRODUCTS: dict[str, Product] = {p.id: p for p in [
    Product("pl_standard", "Personal loan", 11.25, 1.0, 1999, 15000, 12, 60, 25_00_000),
    Product("pl_preapproved", "Pre-approved personal loan", 10.50, 0.0, 999, 999, 12, 48, 8_00_000, "salary_account"),
    Product("home_topup", "Top-up on home loan", 9.25, 0.5, 2500, 10000, 12, 120, 30_00_000, "home_loan"),
]}


@dataclass
class Profile:
    monthly_income: float = 0.0
    existing_emi: float = 0.0
    salary_account: bool = False
    home_loan: bool = False
    amount: float = 0.0
    tenure: int = 36
    purpose: str = ""

    @property
    def emi_capacity(self) -> float:
        return max(0.0, self.monthly_income * FOIR_LIMIT - self.existing_emi)


def available(p: Product, prof: Profile) -> bool:
    return (not p.needs or (p.needs == "salary_account" and prof.salary_account)
            or (p.needs == "home_loan" and prof.home_loan))


def emi(amount: float, annual_rate: float, months: int) -> float:
    r = annual_rate / 1200
    if months <= 0:
        return 0.0
    if r == 0:
        return amount / months
    return amount * r * (1 + r) ** months / ((1 + r) ** months - 1)


def max_principal(capacity: float, annual_rate: float, months: int) -> float:
    r = annual_rate / 1200
    if capacity <= 0 or months <= 0:
        return 0.0
    return capacity * ((1 + r) ** months - 1) / (r * (1 + r) ** months)


def apr(amount: float, fee: float, payment: float, months: int) -> float:
    """Annual percentage rate including the processing fee (bisection on the monthly rate)."""
    net = amount - fee
    lo, hi = 0.0, 0.1
    for _ in range(80):
        mid = (lo + hi) / 2
        pv = payment * months if mid == 0 else payment * (1 - (1 + mid) ** -months) / mid
        lo, hi = (mid, hi) if pv > net else (lo, mid)
    return lo * 1200


@dataclass
class Quote:
    product: Product
    amount: float
    tenure: int
    emi: float
    fee: float
    apr: float
    total_interest: float
    total_payable: float
    affordable: bool
    problem: str = ""


def quote(product_id: str, amount: float, tenure: int, prof: Profile) -> Quote:
    p = PRODUCTS.get(product_id)
    if not p:
        raise ValueError(f"Unknown product {product_id!r}")
    amount, tenure = float(amount), int(tenure)
    e = emi(amount, p.annual_rate, tenure)
    fee = p.fee(amount)
    q = Quote(p, amount, tenure, e, fee, apr(amount, fee, e, tenure), e * tenure - amount, e * tenure + fee, True)
    if not available(p, prof):
        q.affordable, q.problem = False, f"{p.name} needs a {p.needs.replace('_', ' ')} with us."
    elif not p.min_tenure <= tenure <= p.max_tenure:
        q.affordable, q.problem = False, f"{p.name} tenure is {p.min_tenure} to {p.max_tenure} months."
    elif amount < MIN_AMOUNT or amount > p.max_amount:
        q.affordable, q.problem = False, f"{p.name} amount is ₹{MIN_AMOUNT:,.0f} to ₹{p.max_amount:,.0f}."
    elif e > prof.emi_capacity:
        q.affordable = False
        q.problem = (f"EMI of {inr(e)} is above what fits your income ({inr(prof.emi_capacity)} a month "
                     f"after existing EMIs). Try a smaller amount or a longer tenure.")
    return q


def best_amount(p: Product, prof: Profile, tenure: int) -> float:
    t = min(max(tenure, p.min_tenure), p.max_tenure)
    return min(p.max_amount, max_principal(prof.emi_capacity, p.annual_rate, t))


def inr(v: float) -> str:
    """Indian digit grouping: 12,34,567."""
    n = int(round(v))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-₹" if n < 0 else "₹") + s
