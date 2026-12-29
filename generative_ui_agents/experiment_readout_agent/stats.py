"""A/B test readout: the statistics and the decision rules, in plain code.

All experiments and numbers are invented. Two-sided tests at 95%; no model does any maths.

  * Sample ratio mismatch (SRM): a chi-square test of the users in each arm against the planned
    split. p below 0.001 means the assignment is broken, so no result can be trusted.
  * Primary metric (conversion): difference in proportions with a 95% interval and a p-value.
  * Revenue per user: Welch's difference in means with a 95% interval.
  * Guardrails: each has a margin it must not get worse by (non-inferiority on the interval's worst end).
  * Peeking: before the planned sample is reached, a "significant" result isn't a decision; the
    readout says how far along the test is and what the interval would shrink to at full size.
  * Segments are shown for understanding only: with several slices, one will look different by chance.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

Z95 = 1.959964


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def p_two_sided(z: float) -> float:
    return 2 * (1 - phi(abs(z)))


def chi2_1df_p(x2: float) -> float:
    return p_two_sided(math.sqrt(max(x2, 0)))  # chi-square with 1 df is a squared normal


@dataclass
class Arm:
    users: int
    conversions: int
    revenue_mean: float  # ₹ per user
    revenue_sd: float
    guard: dict  # guardrail name -> value (rate or ms)


@dataclass
class Guardrail:
    name: str
    unit: str  # "%" (rate) or "ms"
    margin: float  # worst acceptable increase (absolute, in the unit)
    lower_is_better: bool = True


@dataclass
class Experiment:
    key: str
    name: str
    hypothesis: str
    owner: str
    days_run: int
    days_planned: int
    planned_users: int  # per arm
    split: float  # share planned for B
    a: Arm
    b: Arm
    guardrails: list[Guardrail]
    segments: dict = field(default_factory=dict)  # name -> (Arm A, Arm B) for conversion only


def srm(e: Experiment) -> tuple[float, float]:
    n = e.a.users + e.b.users
    exp_b = n * e.split
    exp_a = n - exp_b
    x2 = (e.a.users - exp_a) ** 2 / exp_a + (e.b.users - exp_b) ** 2 / exp_b
    return x2, chi2_1df_p(x2)


def prop_diff(a: Arm, b: Arm) -> dict:
    pa, pb = a.conversions / a.users, b.conversions / b.users
    se = math.sqrt(pa * (1 - pa) / a.users + pb * (1 - pb) / b.users)
    d = pb - pa
    pooled = (a.conversions + b.conversions) / (a.users + b.users)
    se0 = math.sqrt(pooled * (1 - pooled) * (1 / a.users + 1 / b.users))
    return {"a": pa, "b": pb, "diff": d, "lo": d - Z95 * se, "hi": d + Z95 * se, "p": p_two_sided(d / se0),
            "rel": d / pa if pa else 0.0, "se": se}


def mean_diff(a: Arm, b: Arm) -> dict:
    se = math.sqrt(a.revenue_sd ** 2 / a.users + b.revenue_sd ** 2 / b.users)
    d = b.revenue_mean - a.revenue_mean
    return {"a": a.revenue_mean, "b": b.revenue_mean, "diff": d, "lo": d - Z95 * se, "hi": d + Z95 * se,
            "p": p_two_sided(d / se)}


def guardrail_checks(e: Experiment) -> list[dict]:
    out = []
    for g in e.guardrails:
        va, vb = e.a.guard[g.name], e.b.guard[g.name]
        if g.unit == "%":
            pa, pb = va / 100, vb / 100
            se = math.sqrt(pa * (1 - pa) / e.a.users + pb * (1 - pb) / e.b.users) * 100
        else:
            se = 0.02 * va  # p95 latency: a stable estimate from the load test harness (demo assumption)
        d = vb - va
        worst = d + Z95 * se if g.lower_is_better else -(d - Z95 * se)
        state = "ok" if worst <= g.margin else ("harmed" if d - Z95 * se > g.margin else "unclear")
        out.append({"name": g.name, "a": va, "b": vb, "unit": g.unit, "diff": d, "worst": worst, "margin": g.margin,
                    "state": state})
    return out


def full_size_halfwidth(e: Experiment) -> float:
    """95% half-width of the conversion difference if the test runs to its planned size."""
    r = prop_diff(e.a, e.b)
    scale = math.sqrt(((e.a.users + e.b.users) / 2) / e.planned_users)
    return Z95 * r["se"] * scale


def decide(e: Experiment) -> dict:
    x2, p_srm = srm(e)
    conv = prop_diff(e.a, e.b)
    guards = guardrail_checks(e)
    done = min(e.a.users, e.b.users) >= e.planned_users
    harmed = [g for g in guards if g["state"] == "harmed"]
    unclear = [g for g in guards if g["state"] == "unclear"]
    if p_srm < 0.001:
        return {"decision": "Don't trust this result", "tone": "negative",
                "why": f"Sample ratio mismatch: {e.a.users:,} vs {e.b.users:,} users against a planned "
                       f"{round((1 - e.split) * 100)}/{round(e.split * 100)} split (p < 0.001). Assignment or logging "
                       "is broken; fix it and rerun before reading any metric."}
    if harmed:
        return {"decision": "Stop the test", "tone": "negative",
                "why": f"{harmed[0]['name']} is worse than its {harmed[0]['margin']:g}{harmed[0]['unit']} margin, whatever "
                       "the conversion result."}
    if not done:
        return {"decision": "Keep running", "tone": "attention",
                "why": f"Day {e.days_run} of {e.days_planned}: {min(e.a.users, e.b.users):,} of {e.planned_users:,} users per "
                       f"arm. Deciding now on a p of {conv['p']:.3f} would be peeking; at full size the interval would be "
                       f"about ±{full_size_halfwidth(e) * 100:.2f} points."}
    if conv["lo"] > 0 and not unclear:
        return {"decision": "Ship B", "tone": "positive",
                "why": f"Conversion up {conv['diff'] * 100:+.2f} points (95% CI {conv['lo'] * 100:+.2f} to "
                       f"{conv['hi'] * 100:+.2f}) and every guardrail inside its margin."}
    if conv["lo"] > 0:
        return {"decision": "Ship B with a watch", "tone": "attention",
                "why": f"Conversion is up, but {unclear[0]['name']} can't be ruled out as worse than its margin; ship "
                       "behind a flag and watch it for two weeks."}
    if conv["hi"] < 0:
        return {"decision": "Keep A", "tone": "negative", "why": "B lowers conversion; the whole interval is below zero."}
    return {"decision": "No detectable effect", "tone": "neutral",
            "why": f"The interval ({conv['lo'] * 100:+.2f} to {conv['hi'] * 100:+.2f} points) includes zero at full size. "
                   "Decide on cost and simplicity, not on this metric."}


GUARDS = [Guardrail("Page load p95", "ms", 150), Guardrail("Refund rate", "%", 0.5), Guardrail("Support contacts", "%", 0.5)]

EXPERIMENTS = {
    "checkout": Experiment(
        "checkout", "One-page checkout", "A one-page checkout lifts order conversion by cutting steps.", "Growth team",
        14, 14, 40_000, 0.5,
        Arm(40_210, 2_895, 412.0, 1_350.0, {"Page load p95": 1_820, "Refund rate": 2.1, "Support contacts": 3.4}),
        Arm(40_118, 3_168, 431.0, 1_390.0, {"Page load p95": 1_905, "Refund rate": 2.2, "Support contacts": 3.5}),
        GUARDS,
        {"Mobile": (Arm(26_100, 1_701, 0, 1, {}), Arm(26_050, 1_962, 0, 1, {})),
         "Desktop": (Arm(14_110, 1_194, 0, 1, {}), Arm(14_068, 1_206, 0, 1, {})),
         "New customers": (Arm(17_900, 1_020, 0, 1, {}), Arm(17_860, 1_160, 0, 1, {})),
         "Returning": (Arm(22_310, 1_875, 0, 1, {}), Arm(22_258, 2_008, 0, 1, {}))}),
    "pricing": Experiment(
        "pricing", "Annual plan shown first", "Showing the annual plan first raises the share of annual sign-ups.",
        "Monetisation team", 14, 14, 15_000, 0.5,
        Arm(16_420, 1_150, 980.0, 2_900.0, {"Page load p95": 1_400, "Refund rate": 1.0, "Support contacts": 1.8}),
        Arm(14_980, 1_196, 1_040.0, 3_050.0, {"Page load p95": 1_410, "Refund rate": 1.1, "Support contacts": 1.9}),
        GUARDS, {}),
    "recs": Experiment(
        "recs", "New 'buy it again' row", "A personalised 'buy it again' row on the home page lifts orders.",
        "Personalisation team", 4, 14, 50_000, 0.5,
        Arm(14_310, 1_002, 388.0, 1_200.0, {"Page load p95": 1_600, "Refund rate": 1.9, "Support contacts": 2.9}),
        Arm(14_295, 1_101, 401.0, 1_230.0, {"Page load p95": 1_640, "Refund rate": 1.9, "Support contacts": 2.9}),
        GUARDS, {}),
}
