"""Demo data for a D2C home and lifestyle retailer in India.

Orders, customers and an inbox of open support tickets. Everything is
invented. Dates are relative to a fixed "today" so tests are stable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

TODAY = date(2026, 12, 27)


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    category: str  # used for return eligibility
    qty: int
    price: float
    pieces: int = 1  # pieces per unit, e.g. a 12-piece dinner set

    @property
    def piece_price(self) -> float:
        return self.price / self.pieces


@dataclass(frozen=True)
class Order:
    order_id: str
    customer: str
    customer_tier: str  # regular | gold
    ordered_on: date
    delivery_status: str  # delivered | in_transit | lost_in_transit
    delivered_on: date | None
    payment: str
    items: tuple[Item, ...]
    shipping_fee: float = 0.0
    refunds_last_90_days: int = 0

    @property
    def total(self) -> float:
        return sum(i.qty * i.price for i in self.items) + self.shipping_fee


@dataclass
class Ticket:
    ticket_id: str
    order_id: str
    channel: str
    received: str
    message: str
    status: str = "open"  # open | resolved | escalated | rejected
    resolution: dict = field(default_factory=dict)


ORDERS: dict[str, Order] = {o.order_id: o for o in [
    Order("OD-58213", "Ananya Rao", "gold", date(2026, 12, 18), "delivered", date(2026, 12, 21), "UPI",
          (Item("CER-DIN-12", "Stoneware dinner set, 12 pcs", "kitchen", 1, 3499.0, 12),), 0, 0),
    Order("OD-58190", "Rahul Mehta", "regular", date(2026, 12, 10), "lost_in_transit", None, "Credit card",
          (Item("LMP-BRS-01", "Brass table lamp", "decor", 1, 2799.0),
           Item("BLB-LED-02", "Warm LED bulb, pack of 2", "decor", 1, 349.0)), 99.0, 0),
    Order("OD-57944", "Priya Nair", "regular", date(2026, 11, 20), "delivered", date(2026, 11, 24), "UPI",
          (Item("BED-CTN-KS", "Cotton bedsheet, king size", "linen", 2, 1899.0),), 0, 0),
    Order("OD-58260", "Vikram Singh", "regular", date(2026, 12, 19), "delivered", date(2026, 12, 22), "Debit card",
          (Item("CHR-WOD-04", "Teak dining chairs, set of 4", "furniture", 1, 18999.0, 4),), 0, 0),
    Order("OD-58301", "Sneha Iyer", "regular", date(2026, 12, 20), "delivered", date(2026, 12, 23), "Cash on delivery",
          (Item("TWL-BMB-06", "Bamboo towel set, 6 pcs", "linen", 1, 1599.0),
           Item("SOP-HND-03", "Handmade soap, pack of 3", "personal_care", 1, 450.0)), 0, 3),
    Order("OD-58277", "Arjun Das", "gold", date(2026, 12, 21), "delivered", date(2026, 12, 24), "UPI",
          (Item("CUS-VEL-02", "Velvet cushion covers, pair", "decor", 1, 1299.0),), 0, 0),
]}

INBOX: list[Ticket] = [
    Ticket("TCK-9101", "OD-58213", "Email", "2026-12-26 10:14",
           "Hi, my dinner set (order OD-58213) arrived on the 21st and two plates and a bowl were cracked inside the box. "
           "Photos attached. I'd like a refund for the broken pieces or a replacement, whichever is faster."),
    Ticket("TCK-9102", "OD-58190", "Chat", "2026-12-26 18:40",
           "Order OD-58190 still shows in transit, it's been more than two weeks. The courier says it's lost. "
           "I want my money back please, this was a gift."),
    Ticket("TCK-9103", "OD-57944", "Email", "2026-12-27 09:05",
           "The bedsheets from OD-57944 feel thinner than shown in the pictures. Can I return them for a refund?"),
    Ticket("TCK-9104", "OD-58260", "Phone", "2026-12-27 11:30",
           "OD-58260: one of the four chairs has a broken leg joint, it wobbles badly. Customer wants a full refund "
           "for the whole set and says he will not reorder."),
    Ticket("TCK-9105", "OD-58301", "Chat", "2026-12-27 12:02",
           "Towels from OD-58301 are a different colour from what I ordered. Refund please."),
]


def find_ticket(ticket_id: str, inbox: list[Ticket]) -> Ticket | None:
    return next((t for t in inbox if t.ticket_id == ticket_id), None)
