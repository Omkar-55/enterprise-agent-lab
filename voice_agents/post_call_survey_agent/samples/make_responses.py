"""Generate the synthetic month of survey responses in samples/responses.csv (seeded, so it's reproducible).

Built so the analysis has something real to find: one technician gets more lateness complaints,
repeat visits drag NPS hardest, and one technician has too few responses to judge.

    python samples/make_responses.py
"""

from __future__ import annotations

import csv
import random
import re
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
rng = random.Random(7)

pool = []
for f in ("verbatims.csv", "verbatims_holdout.csv"):
    for r in csv.DictReader((HERE / f).open()):
        pool.append((r["verbatim"], [c for c in r["gold_codes"].split(";") if c]))
NEG = {"safety_concern", "technician_punctuality", "technician_conduct", "not_fixed", "parts_delay", "pricing",
       "billing_error", "booking_experience", "communication"}

# technician: (number of jobs, extra weight on lateness/conduct complaints)
TECHS = {"Ravi": (60, 0.0), "Imran": (55, 1.5), "Deepa": (45, 0.0), "Sunil": (6, 0.0)}
APPLIANCES = ["washing machine", "refrigerator", "air conditioner", "microwave", "water purifier", "dishwasher", "chimney"]


def weight(codes, bad_tech):
    w = 1.0
    if not codes:
        w = 1.5
    elif all(c not in NEG for c in codes):
        w = 5.0                                     # most comments are positive
    if bad_tech and ({"technician_punctuality", "technician_conduct"} & set(codes)):
        w *= 1 + bad_tech * 3
    return w


def scores(codes):
    neg = [c for c in codes if c in NEG]
    if "not_fixed" in neg:
        nps = rng.choice([0, 1, 2, 3, 3, 4, 5])
        resolved = rng.choice(["no", "no", "partial"])
    elif neg:
        nps = rng.choice([3, 4, 5, 5, 6, 6, 7, 8])
        resolved = rng.choice(["yes", "yes", "yes", "partial"])
    elif codes:
        nps = rng.choice([8, 9, 9, 10, 10, 10])
        resolved = "yes"
    else:
        nps = rng.choice([6, 7, 7, 8, 8, 9])
        resolved = rng.choice(["yes", "yes", "partial"])
    csat = max(1, min(5, round(nps / 2) + rng.choice([-1, 0, 0, 0, 1])))
    return csat, resolved, nps


rows, n = [], 0
for tech, (jobs, bad) in TECHS.items():
    weights = [weight(c, bad) for _, c in pool]
    for _ in range(jobs):
        text, codes = rng.choices(pool, weights)[0]
        text = re.sub(r"\b(Ravi|Deepa|Imran)\b", tech, text)
        csat, resolved, nps = scores(codes)
        n += 1
        rows.append({"job_id": f"J-{4000 + n}", "date": (date(2026, 12, 1) + timedelta(days=rng.randrange(28))).isoformat(),
                     "technician": tech, "appliance": rng.choice(APPLIANCES), "csat": csat, "resolved": resolved,
                     "nps": nps, "callback_consent": "yes" if nps <= 6 and rng.random() < 0.7 else "no", "verbatim": text})
rows.sort(key=lambda r: (r["date"], r["job_id"]))
with (HERE / "responses.csv").open("w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"wrote {len(rows)} responses")
