"""Generate the synthetic sales dataset (deterministic, seed 7).

A consumer goods company selling across India: 2 years x 12 months x 4 regions
x 4 channels x 4 categories = 1,536 rows. Numbers are invented but shaped like
real FMCG data: seasonality (summer beverages, festive Q4), quick commerce
growing fast, general trade flat, and one region missing target.

Run:  python data/generate_data.py   (writes data/sales.csv)
"""

import csv
import math
import random
from pathlib import Path

random.seed(7)
REGIONS = {"North": 1.10, "South": 1.25, "East": 0.70, "West": 1.00}
CHANNELS = {"General Trade": 1.6, "Modern Trade": 0.9, "E-commerce": 0.6, "Quick Commerce": 0.35}
CATEGORIES = {"Beverages": (1.0, 0.34), "Snacks": (0.9, 0.38), "Personal Care": (0.8, 0.46), "Home Care": (0.7, 0.41)}
GROWTH = {"General Trade": 0.01, "Modern Trade": 0.06, "E-commerce": 0.18, "Quick Commerce": 0.65}
PRICE = {"Beverages": 42, "Snacks": 28, "Personal Care": 135, "Home Care": 96}


def season(month: int, category: str) -> float:
    s = 1 + 0.08 * math.sin((month - 1) / 12 * 2 * math.pi)
    if category == "Beverages":
        s *= 1.35 if month in (4, 5, 6) else 0.9 if month in (12, 1) else 1.0
    if month in (10, 11):  # festive season
        s *= 1.18
    return s


rows = []
for year in (2025, 2026):
    for month in range(1, 13):
        t = (year - 2025) + (month - 1) / 12
        for region, r_w in REGIONS.items():
            for channel, c_w in CHANNELS.items():
                for category, (k_w, margin) in CATEGORIES.items():
                    base = 1_00_00_000 * r_w * c_w * k_w / 16  # rupees per month per cell
                    growth = (1 + GROWTH[channel]) ** t
                    if region == "East" and year == 2026 and month >= 7:
                        growth *= 0.88  # a distributor issue in H2 2026
                    revenue = base * growth * season(month, category) * random.uniform(0.93, 1.07)
                    target = base * (1 + GROWTH[channel] * 0.9) ** t * season(month, category) * 1.03
                    m = margin + (-0.04 if channel == "Modern Trade" else 0.02 if channel == "Quick Commerce" else 0)
                    rows.append({
                        "month": f"{year}-{month:02d}", "region": region, "channel": channel, "category": category,
                        "revenue": round(revenue), "target": round(target),
                        "gross_margin": round(revenue * (m + random.uniform(-0.015, 0.015))),
                        "units": round(revenue / PRICE[category]),
                    })

out = Path(__file__).with_name("sales.csv")
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"wrote {len(rows)} rows to {out}")
