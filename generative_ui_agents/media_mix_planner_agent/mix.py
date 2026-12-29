"""Channel response curves and a budget allocator for a campaign.

Each channel's result grows with spend but with diminishing returns:
    result(spend) = ceiling × (1 − e^(−spend / scale))
so the first lakh in a channel buys more than the tenth. The allocator hands
out the budget one step at a time to whichever channel adds the most for the
next step, within each channel's minimum and maximum share.

The channels, curves and costs are invented for the demo. A real team would
fit the curves from past campaigns (marketing mix modelling).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

STEP = 50_000  # allocate in ₹50,000 steps
CMO_THRESHOLD = 40_00_000


@dataclass
class Channel:
    id: str
    name: str
    reach_ceiling: float  # people, over the campaign
    trial_ceiling: float  # first purchases, over the campaign
    scale: float  # ₹; spend at which the channel reaches ~63% of its ceiling
    min_share: float
    max_share: float
    note: str = ""


CHANNELS = [
    Channel("video", "Online video (YouTube, OTT)", 9_000_000, 26_000, 18_00_000, 0.10, 0.45),
    Channel("social", "Social (Instagram, Facebook)", 6_500_000, 34_000, 12_00_000, 0.10, 0.40),
    Channel("search", "Search ads", 900_000, 22_000, 4_00_000, 0.05, 0.20, "Captures people already looking"),
    Channel("qcom", "Quick-commerce in-app ads", 1_400_000, 41_000, 6_00_000, 0.05, 0.30, "Closest to the purchase"),
    Channel("ooh", "Outdoor near stores", 3_000_000, 9_000, 10_00_000, 0.00, 0.20),
    Channel("influencer", "Regional food creators", 2_200_000, 15_000, 5_00_000, 0.00, 0.15,
            "Needs brand-safety review of each creator"),
]
BY_ID = {c.id: c for c in CHANNELS}
GOALS = {"trial": "First purchases", "reach": "People reached"}


def result(c: Channel, spend: float, goal: str) -> float:
    ceiling = c.trial_ceiling if goal == "trial" else c.reach_ceiling
    return ceiling * (1 - math.exp(-spend / c.scale))


def optimise(budget: float, goal: str, locked: dict[str, float] | None = None) -> dict[str, float]:
    """Greedy marginal allocation. `locked` fixes some channels' spend (₹)."""
    locked = locked or {}
    alloc = {c.id: max(c.min_share * budget, 0.0) for c in CHANNELS}
    alloc.update(locked)
    remaining = budget - sum(alloc.values())
    while remaining >= STEP:
        best, gain = None, 0.0
        for c in CHANNELS:
            if c.id in locked or alloc[c.id] + STEP > c.max_share * budget + 1e-6:
                continue
            g = result(c, alloc[c.id] + STEP, goal) - result(c, alloc[c.id], goal)
            if g > gain:
                best, gain = c.id, g
        if best is None:
            break
        alloc[best] += STEP
        remaining -= STEP
    return alloc


def check(budget: float, alloc: dict[str, float]) -> list[tuple[str, str]]:
    """(kind, message); kind is "block" (fix before submitting) or "review" (needs a person)."""
    out = []
    total = sum(alloc.values())
    if abs(total - budget) > STEP:
        out.append(("block", f"Channels add up to {inr(total)}, not the {inr(budget)} budget."))
    for c in CHANNELS:
        share = alloc.get(c.id, 0) / budget if budget else 0
        if share < c.min_share - 1e-6:
            out.append(("block", f"{c.name} is below its {c.min_share:.0%} minimum."))
        if share > c.max_share + 1e-6:
            out.append(("block", f"{c.name} is above its {c.max_share:.0%} maximum."))
    if alloc.get("influencer", 0) > 0:
        out.append(("review", "Brand safety has to review each creator before the influencer spend goes live."))
    if budget > CMO_THRESHOLD:
        out.append(("review", f"Budgets above {inr(CMO_THRESHOLD)} need the CMO's sign-off."))
    return out


def totals(alloc: dict[str, float]) -> dict[str, float]:
    trial = sum(result(BY_ID[k], v, "trial") for k, v in alloc.items())
    reach = sum(result(BY_ID[k], v, "reach") for k, v in alloc.items())
    spend = sum(alloc.values())
    return {"trial": trial, "reach": reach, "cpa": spend / trial if trial else 0}


def curve_points(goal: str, budget: float) -> list[dict]:
    """Points for the response-curve chart."""
    pts = []
    for c in CHANNELS:
        for i in range(0, 21):
            s = c.max_share * budget * i / 20
            pts.append({"channel": c.name, "spend_lakh": round(s / 1e5, 2), "result": round(result(c, s, goal))})
    return pts


def inr(x: float) -> str:
    s = str(int(round(x)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


def lakh(x: float) -> str:
    return f"₹{x / 1e5:.1f} L"
