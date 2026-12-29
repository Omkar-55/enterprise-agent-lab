"""Catalogue, retailers and the order book for a fictional FMCG distributor."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOG = yaml.safe_load((ROOT / "catalog.yaml").read_text())

_RETAILERS = {
    "R-101": {"shop": "Lakshmi Kirana Stores", "owner": "Venkatesh", "phone": "+91 98450 70001", "credit_limit": 60000,
              "outstanding": 18000, "credit_hold": False,
              "last_order": [{"sku": "TEA-PRM-1K", "cases": 5}, {"sku": "BIS-GLU-250", "cases": 10}, {"sku": "SLT-SAG-1K", "cases": 2}]},
    "R-102": {"shop": "Sri Sai Provisions", "owner": "Farida", "phone": "+91 99000 70002", "credit_limit": 30000,
              "outstanding": 27500, "credit_hold": False, "last_order": [{"sku": "ATT-KHT-5K", "cases": 6}]},
    "R-103": {"shop": "Green Basket Mart", "owner": "Harish", "phone": "+91 90080 70003", "credit_limit": 80000,
              "outstanding": 92000, "credit_hold": True, "last_order": [{"sku": "NDL-QCK-70", "cases": 4}]},
    "R-104": {"shop": "Annapurna Super Market", "owner": "Meenakshi", "phone": "+91 97400 70004", "credit_limit": 150000,
              "outstanding": 20000, "credit_hold": False,
              "last_order": [{"sku": "TEA-PRM-1K", "cases": 10}, {"sku": "OIL-SUN-1L", "cases": 8}]},
}


@dataclass
class Books:
    items: dict = field(default_factory=lambda: {i["sku"]: copy.deepcopy(i) for i in CATALOG["items"]})
    retailers: dict = field(default_factory=lambda: copy.deepcopy(_RETAILERS))
    orders: list = field(default_factory=list)
