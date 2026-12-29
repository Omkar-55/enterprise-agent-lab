"""Price book, discount policy and deal maths for a B2B software quote.

The product is a warehouse management platform sold per site and per user,
with add-ons and one-off implementation services. Everything is invented.

Policy in one place:
- volume and multi-year discounts are automatic and don't need approval
- the extra discount a rep gives needs an approver by size
- services can't be discounted more than 10%
- the gross margin can't drop below 60% without the CFO
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

PRICE_BOOK = {
    "site": {"label": "Platform, per site", "unit": "site / year", "list": 6_00_000, "cost": 1_20_000,
             "recurring": True},
    "user": {"label": "User seats", "unit": "user / year", "list": 9_000, "cost": 1_500, "recurring": True},
    "analytics": {"label": "Analytics add-on", "unit": "site / year", "list": 1_50_000, "cost": 30_000,
                  "recurring": True},
    "api": {"label": "API and integrations add-on", "unit": "site / year", "list": 90_000, "cost": 15_000,
            "recurring": True},
    "premium_support": {"label": "Premium support (24x7)", "unit": "% of subscription", "list": 0.15,
                        "cost": 0.06, "recurring": True},
    "implementation": {"label": "Implementation", "unit": "site, one-off", "list": 4_00_000, "cost": 2_60_000,
                       "recurring": False},
}

TERM_DISCOUNT = {1: 0.0, 2: 0.04, 3: 0.08}  # automatic, for committing longer
PAYMENT_UPLIFT = {"annual": 0.0, "quarterly": 0.03}  # paying quarterly costs a little more
MAX_SERVICES_DISCOUNT = 0.10
MARGIN_FLOOR = 0.60
APPROVAL_TIERS = [(0.10, "Account executive"), (0.20, "Sales manager"), (0.30, "VP sales"), (1.0, "CFO")]


def volume_discount(users: int) -> float:
    """Automatic seat discount by volume."""
    return 0.15 if users >= 500 else 0.10 if users >= 200 else 0.05 if users >= 100 else 0.0


@dataclass
class Config:
    sites: int = 1
    users: int = 50
    addons: list[str] = field(default_factory=list)  # "analytics", "api", "premium_support"
    term_years: int = 1
    payment: str = "annual"
    discount: float = 0.0  # extra discount the rep gives on subscription, 0-0.5
    services_discount: float = 0.0


@dataclass
class Line:
    item: str
    qty: float
    list_total: float
    net_total: float
    cost_total: float
    note: str = ""


@dataclass
class Deal:
    lines: list[Line]
    acv: float  # annual contract value, recurring, after all discounts
    tcv: float  # total contract value incl. one-off services
    list_acv: float
    effective_discount: float  # off list, recurring
    margin: float  # gross margin over the term
    approver: str
    problems: list[str]
    notes: list[str]


def price(c: Config) -> Deal:
    problems: list[str] = []
    notes: list[str] = []
    if c.term_years not in TERM_DISCOUNT:
        problems.append("Term must be 1, 2 or 3 years.")
        c.term_years = 1
    if c.payment not in PAYMENT_UPLIFT:
        problems.append("Payment must be annual or quarterly.")
        c.payment = "annual"
    if c.services_discount > MAX_SERVICES_DISCOUNT:
        problems.append(f"Services can't be discounted more than {MAX_SERVICES_DISCOUNT:.0%}.")
    vol = volume_discount(c.users)
    term = TERM_DISCOUNT[c.term_years]
    uplift = PAYMENT_UPLIFT[c.payment]
    lines: list[Line] = []

    def recurring(key: str, qty: float, auto: float, note: str) -> None:
        p = PRICE_BOOK[key]
        lst = p["list"] * qty
        net = lst * (1 - auto) * (1 - term) * (1 - c.discount) * (1 + uplift)
        lines.append(Line(p["label"], qty, lst, net, p["cost"] * qty, note))

    recurring("site", c.sites, 0.0, "")
    recurring("user", c.users, vol, f"{vol:.0%} volume discount" if vol else "")
    for a in ("analytics", "api"):
        if a in c.addons:
            recurring(a, c.sites, 0.0, "")
    if "premium_support" in c.addons:
        base_list = sum(l.list_total for l in lines)
        base_net = sum(l.net_total for l in lines)
        p = PRICE_BOOK["premium_support"]
        lines.append(Line(p["label"], 1, base_list * p["list"], base_net * p["list"], base_net * p["cost"],
                          f"{p['list']:.0%} of subscription"))
    impl = PRICE_BOOK["implementation"]
    svc_disc = min(c.services_discount, MAX_SERVICES_DISCOUNT)
    impl_line = Line(impl["label"], c.sites, impl["list"] * c.sites, impl["list"] * c.sites * (1 - svc_disc),
                     impl["cost"] * c.sites, f"{svc_disc:.0%} off" if svc_disc else "One-off")
    list_acv = sum(l.list_total for l in lines)
    acv = sum(l.net_total for l in lines)
    tcv = acv * c.term_years + impl_line.net_total
    cost = sum(l.cost_total for l in lines) * c.term_years + impl_line.cost_total
    margin = (tcv - cost) / tcv if tcv else 0.0
    lines.append(impl_line)
    effective = 1 - acv / list_acv if list_acv else 0.0
    approver = next(name for limit, name in APPROVAL_TIERS if c.discount <= limit + 1e-9)
    if margin < MARGIN_FLOOR:
        approver = "CFO"
        notes.append(f"Gross margin {margin:.1%} is below the {MARGIN_FLOOR:.0%} floor, so the CFO has to sign.")
    if term:
        notes.append(f"{term:.0%} multi-year discount for a {c.term_years}-year term (automatic).")
    if uplift:
        notes.append(f"Quarterly payment adds {uplift:.0%}.")
    return Deal(lines, round(acv), round(tcv), round(list_acv), effective, margin, approver, problems, notes)


def options_for_target(c: Config, target_effective: float) -> list[tuple[Config, Deal]]:
    """Structures that get the customer close to the discount they asked for, cheapest approval first.

    Searches term, payment and extra discount (in 1% steps), keeping add-ons
    and volumes the same. Returns up to three: each the smallest extra
    discount that reaches the target for a given term and payment.
    """
    out = []
    for term in (3, 2, 1):
        for pay in ("annual", "quarterly"):
            for d in range(0, 51):
                trial = Config(c.sites, c.users, list(c.addons), term, pay, d / 100, c.services_discount)
                deal = price(trial)
                if deal.effective_discount + 1e-9 >= target_effective:
                    out.append((trial, deal))
                    break
    rank = {name: i for i, (_, name) in enumerate(APPROVAL_TIERS)}
    out.sort(key=lambda x: (rank[x[1].approver], x[0].discount, -x[1].margin))
    seen, unique = set(), []
    for cfg, deal in out:
        key = (cfg.term_years, cfg.payment)
        if key not in seen:
            seen.add(key)
            unique.append((cfg, deal))
    return unique[:3]


def inr(x: float) -> str:
    s = str(int(math.floor(x + 0.5)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])
