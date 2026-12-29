"""Mock order-management backend for the demo.

Everything here is fictional sample data for an invented retailer ("ShopSphere").
In a real deployment these functions would call the OMS, CRM and ticketing APIs.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from datetime import date

# A fixed "today" keeps return-window maths deterministic in tests and demos.
DEMO_TODAY = date.fromisoformat(os.getenv("DEMO_TODAY", "2026-12-28"))

# Refunds above this need a human reviewer (a typical fraud/abuse control).
AUTO_REFUND_LIMIT_INR = int(os.getenv("AUTO_REFUND_LIMIT_INR", "5000"))
RETURN_WINDOW_DAYS = 10
NON_RETURNABLE_CATEGORIES = {"innerwear", "perishable", "gift_card"}

_SEED_ORDERS: dict[str, dict] = {
    "OD48213": {
        "customer_id": "C1001",
        "status": "delivered",
        "delivered_on": "2026-12-24",
        "courier": "SwiftRoute",
        "items": [
            {"sku": "SKU-KTL-220", "name": "electric kettle", "category": "appliance", "qty": 1, "price_inr": 1899},
            {"sku": "SKU-MUG-002", "name": "ceramic mug set", "category": "kitchen", "qty": 1, "price_inr": 649},
        ],
    },
    "OD55102": {
        "customer_id": "C1002",
        "status": "in_transit",
        "eta": "2026-12-30",
        "courier": "ParcelWay",
        "last_scan": "Reached Bengaluru hub",
        "items": [
            {"sku": "SKU-HPH-910", "name": "noise cancelling headphones", "category": "electronics", "qty": 1, "price_inr": 12499},
        ],
    },
    "OD60877": {
        "customer_id": "C1003",
        "status": "delivered",
        "delivered_on": "2026-12-05",
        "courier": "Kestrel Express",
        "items": [
            {"sku": "SKU-RUN-441", "name": "running shoes", "category": "footwear", "qty": 1, "price_inr": 3299},
        ],
    },
    "OD71530": {
        "customer_id": "C1001",
        "status": "delivered",
        "delivered_on": "2026-12-26",
        "courier": "SwiftRoute",
        "items": [
            {"sku": "SKU-SMW-300", "name": "smartwatch", "category": "electronics", "qty": 1, "price_inr": 8999},
            {"sku": "SKU-TSH-118", "name": "cotton innerwear pack", "category": "innerwear", "qty": 1, "price_inr": 799},
        ],
    },
    "OD39004": {
        "customer_id": "C1002",
        "status": "delayed",
        "eta": "2027-01-03",
        "courier": "ParcelWay",
        "last_scan": "Held at Hyderabad hub due to weather",
        "items": [
            {"sku": "SKU-AIR-050", "name": "air fryer", "category": "appliance", "qty": 1, "price_inr": 5499},
        ],
    },
}

_SEED_CUSTOMERS: dict[str, dict] = {
    "C1001": {"first_name": "Priya", "phone": "+91 98450 12345", "tier": "gold"},
    "C1002": {"first_name": "Arjun", "phone": "+91 99000 67890", "tier": "standard"},
    "C1003": {"first_name": "Meera", "phone": "+91 90080 44556", "tier": "standard"},
}


@dataclass
class Store:
    """In-memory backend. Each call session gets its own copy so demos never leak state."""

    orders: dict[str, dict] = field(default_factory=lambda: copy.deepcopy(_SEED_ORDERS))
    customers: dict[str, dict] = field(default_factory=lambda: copy.deepcopy(_SEED_CUSTOMERS))
    tickets: list[dict] = field(default_factory=list)
    returns: list[dict] = field(default_factory=list)

    def next_ticket_id(self) -> str:
        return f"TCK-{7000 + len(self.tickets) + 1}"

    def next_return_id(self) -> str:
        return f"RMA-{3100 + len(self.returns) + 1}"


def sample_order_ids() -> list[str]:
    return sorted(_SEED_ORDERS)
