"""A tiny semantic layer over the sales CSV.

The LLM never writes SQL and never produces numbers. It produces a `Query`
(metric, grouping, filters, period). This module validates the query against
known metrics and dimensions and computes every figure the UI shows.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "sales.csv"

METRICS = {
    "revenue": "Revenue",
    "units": "Units sold",
    "gross_margin_pct": "Gross margin %",
    "target_attainment_pct": "Target attainment %",
}
DIMENSIONS = {"region": "Region", "channel": "Channel", "category": "Category", "month": "Month"}
VALUES = {
    "region": ["North", "South", "East", "West"],
    "channel": ["General Trade", "Modern Trade", "E-commerce", "Quick Commerce"],
    "category": ["Beverages", "Snacks", "Personal Care", "Home Care"],
}
PERIODS = ["2026", "2026-H1", "2026-H2", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4",
           "2025", "2025-H1", "2025-H2", "2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4"]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass
class Query:
    metric: str = "revenue"
    group_by: str = "region"
    period: str = "2026-Q4"
    filters: dict[str, list[str]] = field(default_factory=lambda: {k: [] for k in VALUES})
    chart: str = "bar"  # bar | line
    compare_previous: bool = True

    def normalised(self) -> "Query":
        q = Query(
            metric=self.metric if self.metric in METRICS else "revenue",
            group_by=self.group_by if self.group_by in DIMENSIONS else "region",
            period=self.period if self.period in PERIODS else "2026-Q4",
            filters={k: [v for v in self.filters.get(k, []) if v in VALUES[k]] for k in VALUES},
            chart="line" if self.group_by == "month" else (self.chart if self.chart in ("bar", "line") else "bar"),
            compare_previous=bool(self.compare_previous),
        )
        if q.group_by in q.filters and len(q.filters[q.group_by]) == 1:
            # Grouping by a dimension filtered to one value is a single bar; show the trend instead.
            q.group_by, q.chart = "month", "line"
        return q


@lru_cache(maxsize=1)
def rows() -> tuple[dict, ...]:
    with DATA.open() as f:
        return tuple(
            {**r, **{k: float(r[k]) for k in ("revenue", "target", "gross_margin", "units")}}
            for r in csv.DictReader(f)
        )


def months_in(period: str) -> list[str]:
    year, _, part = period.partition("-")
    if not part:
        ms = range(1, 13)
    elif part.startswith("H"):
        ms = range(1, 7) if part == "H1" else range(7, 13)
    else:
        q = int(part[1])
        ms = range(3 * q - 2, 3 * q + 1)
    return [f"{year}-{m:02d}" for m in ms]


def previous(period: str) -> str | None:
    """Same period last year. Year-on-year is the fair comparison for a seasonal
    business (summer beverages, festive Q4); quarter-on-quarter would mislead."""
    year, _, part = period.partition("-")
    prev = f"{int(year) - 1}" + (f"-{part}" if part else "")
    return prev if prev in PERIODS else None


def period_label(period: str) -> str:
    year, _, part = period.partition("-")
    return f"{part} {year}" if part else f"Calendar {year}"


def _value(metric: str, agg: dict) -> float:
    if metric == "revenue":
        return agg["revenue"]
    if metric == "units":
        return agg["units"]
    if metric == "gross_margin_pct":
        return 100 * agg["gross_margin"] / agg["revenue"] if agg["revenue"] else 0.0
    return 100 * agg["revenue"] / agg["target"] if agg["target"] else 0.0


def _aggregate(selected: list[dict], key) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in selected:
        a = out.setdefault(key(r), {"revenue": 0.0, "target": 0.0, "gross_margin": 0.0, "units": 0.0})
        for k in a:
            a[k] += r[k]
    return out


def _select(q: Query, period: str) -> list[dict]:
    ms = set(months_in(period))
    return [r for r in rows() if r["month"] in ms
            and all(not vals or r[dim] in vals for dim, vals in q.filters.items())]


@dataclass
class Result:
    query: Query
    total: float
    previous_total: float | None
    groups: list[dict]  # {key, label, value, previous, change_pct}


def run(q: Query) -> Result:
    q = q.normalised()
    prev_period = previous(q.period) if q.compare_previous else None
    cur = _select(q, q.period)
    prv = _select(q, prev_period) if prev_period else []

    if q.group_by == "month":
        def key(r):
            return r["month"][5:]  # align months across years
    else:
        def key(r):
            return r[q.group_by]

    cur_g, prv_g = _aggregate(cur, key), _aggregate(prv, key)
    total = _value(q.metric, _aggregate(cur, lambda r: "all").get("all", _zero()))
    prev_total = _value(q.metric, _aggregate(prv, lambda r: "all").get("all", _zero())) if prv else None

    groups = []
    for k in sorted(cur_g):
        v = _value(q.metric, cur_g[k])
        p = _value(q.metric, prv_g[k]) if k in prv_g else None
        groups.append({
            "key": k,
            "label": MONTH_NAMES[int(k) - 1] if q.group_by == "month" else k,
            "value": v,
            "previous": p,
            "change_pct": _change(v, p, q.metric),
        })
    if q.group_by != "month":
        groups.sort(key=lambda g: g["value"], reverse=True)
    return Result(q, total, prev_total, groups)


def _zero() -> dict:
    return {"revenue": 0.0, "target": 0.0, "gross_margin": 0.0, "units": 0.0}


def _change(v: float, p: float | None, metric: str) -> float | None:
    if p in (None, 0):
        return None
    if metric.endswith("_pct"):
        return v - p  # percentage points
    return 100 * (v - p) / p


def fmt(metric: str, v: float | None) -> str:
    if v is None:
        return "–"
    if metric == "revenue":
        return f"₹{v / 1e7:,.2f} Cr" if v >= 1e7 else f"₹{v / 1e5:,.1f} L"
    if metric == "units":
        return f"{v / 1e5:,.1f} L units" if v >= 1e5 else f"{v:,.0f} units"
    return f"{v:.1f}%"


def fmt_change(metric: str, c: float | None) -> str:
    if c is None:
        return ""
    unit = " pts" if metric.endswith("_pct") else "%"
    return f"{c:+.1f}{unit}"
