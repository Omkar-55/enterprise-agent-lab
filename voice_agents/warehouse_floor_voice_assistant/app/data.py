"""Mock warehouse management system (WMS) for a fictional distribution centre.

In production these would be calls to the WMS, EHS (safety) and maintenance systems.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field

SITE = "BLR-DC1"
# Count adjustments bigger than this many units need a supervisor before they post.
ADJUST_APPROVAL_UNITS = int(os.getenv("ADJUST_APPROVAL_UNITS", "10"))

_ITEMS = {
    "SKU-1001": {"name": "steel water bottle 750 ml", "aliases": ["water bottle", "bottle", "steel bottle"], "reorder_point": 60},
    "SKU-1002": {"name": "basmati rice 5 kg bag", "aliases": ["rice", "basmati", "rice bag"], "reorder_point": 40},
    "SKU-1003": {"name": "LED bulb 9 watt pack of 4", "aliases": ["bulb", "led bulb", "bulbs"], "reorder_point": 100},
    "SKU-1004": {"name": "sunflower oil 1 litre", "aliases": ["oil", "sunflower oil", "cooking oil"], "reorder_point": 80},
    "SKU-1005": {"name": "detergent powder 2 kg", "aliases": ["detergent", "washing powder"], "reorder_point": 50},
}

# bin -> {sku, qty, check_digits}. Check digits are printed on each bin label so a picker
# can prove they are at the right location without scanning.
_BINS = {
    "A12-03": {"sku": "SKU-1001", "qty": 48, "check": "47"},
    "A12-04": {"sku": "SKU-1001", "qty": 20, "check": "82"},
    "B04-01": {"sku": "SKU-1002", "qty": 35, "check": "15"},
    "C07-02": {"sku": "SKU-1003", "qty": 260, "check": "63"},
    "C08-02": {"sku": "SKU-1004", "qty": 12, "check": "90"},
    "D02-05": {"sku": "SKU-1005", "qty": 75, "check": "28"},
}

_PICKS = {
    "W17": [
        {"task_id": "PK-501", "bin": "A12-03", "sku": "SKU-1001", "qty": 6, "order": "SO-88120"},
        {"task_id": "PK-502", "bin": "C08-02", "sku": "SKU-1004", "qty": 15, "order": "SO-88120"},
        {"task_id": "PK-503", "bin": "D02-05", "sku": "SKU-1005", "qty": 4, "order": "SO-88131"},
    ],
    "W22": [
        {"task_id": "PK-601", "bin": "B04-01", "sku": "SKU-1002", "qty": 10, "order": "SO-88140"},
    ],
}

WORKERS = {"W17": "Ravi", "W22": "Lakshmi", "S01": "Supervisor Anand"}


@dataclass
class Warehouse:
    items: dict = field(default_factory=lambda: copy.deepcopy(_ITEMS))
    bins: dict = field(default_factory=lambda: copy.deepcopy(_BINS))
    picks: dict = field(default_factory=lambda: copy.deepcopy(_PICKS))
    incidents: list = field(default_factory=list)
    adjustments: list = field(default_factory=list)
    exceptions: list = field(default_factory=list)
    pages: list = field(default_factory=list)  # supervisor pages / alerts sent

    def next_id(self, prefix: str, seq: list, base: int) -> str:
        return f"{prefix}-{base + len(seq) + 1}"
