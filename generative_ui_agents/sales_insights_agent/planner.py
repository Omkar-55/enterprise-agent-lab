"""Question -> Query. Rule-based in mock mode, LLM with a strict schema otherwise.

The model's output is normalised by `Query.normalised()`, so an unknown metric,
a made-up region or an impossible period can't reach the data layer.
"""

from __future__ import annotations

import re

from a2ui_kit.llm import LLM

from semantic import DIMENSIONS, METRICS, PERIODS, VALUES, Query

LATEST_PERIOD = "2026-Q4"


def rule_query(text: str) -> Query:
    t = text.lower()
    metric = ("gross_margin_pct" if "margin" in t
              else "target_attainment_pct" if re.search(r"target|attainment|plan\b", t)
              else "units" if re.search(r"\bunits?\b|volume", t) else "revenue")

    group_by = "region"
    if re.search(r"\b(trend|monthly|month by month|over time|by month)\b", t):
        group_by = "month"
    else:
        for dim in ("channel", "category", "region"):
            if re.search(rf"\b(by|per|across|which|each) {dim}", t) or re.search(rf"\b{dim}(s|-wise| wise)\b", t):
                group_by = dim
                break

    filters = {dim: [v for v in vals if re.search(rf"\b{re.escape(v.lower())}\b", t)] for dim, vals in VALUES.items()}
    if re.search(r"\bq-?commerce\b|\bquick com", t) and "Quick Commerce" not in filters["channel"]:
        filters["channel"].append("Quick Commerce")
    if re.search(r"\bgt\b", t):
        filters["channel"].append("General Trade")
    if re.search(r"\bmt\b", t):
        filters["channel"].append("Modern Trade")

    period = LATEST_PERIOD
    year = "2025" if "2025" in t or "last year" in t else "2026"
    if m := re.search(r"\bq([1-4])\b", t):
        period = f"{year}-Q{m.group(1)}"
    elif m := re.search(r"\bh([12])\b", t):
        period = f"{year}-H{m.group(1)}"
    elif re.search(r"\b(this year|full year|ytd|year to date|2026|2025|last year|annual)\b", t):
        period = year
    elif "last quarter" in t:
        period = "2026-Q3"
    if group_by == "month" and period.count("-") and period[5] == "Q":
        period = period[:4]  # a monthly trend needs more than three points

    return Query(metric=metric, group_by=group_by, period=period, filters=filters,
                 chart="line" if group_by == "month" else "bar", compare_previous=True).normalised()


QUERY_SCHEMA = {
    "type": "object",
    "properties": {
        "metric": {"type": "string", "enum": list(METRICS)},
        "group_by": {"type": "string", "enum": list(DIMENSIONS)},
        "period": {"type": "string", "enum": PERIODS},
        "region": {"type": "array", "items": {"type": "string", "enum": VALUES["region"]}},
        "channel": {"type": "array", "items": {"type": "string", "enum": VALUES["channel"]}},
        "category": {"type": "array", "items": {"type": "string", "enum": VALUES["category"]}},
        "compare_previous": {"type": "boolean"},
    },
    "required": ["metric", "group_by", "period", "region", "channel", "category", "compare_previous"],
    "additionalProperties": False,
}


def llm_query(llm: LLM, text: str) -> Query:
    system = (
        "You translate a business question about sales into a query for a semantic layer. Data covers Jan 2025 to "
        f"Dec 2026 for a consumer goods company in India; the latest period is {LATEST_PERIOD}. 'Last quarter' "
        "means 2026-Q3. Metrics: " + ", ".join(f"{k} ({v})" for k, v in METRICS.items()) + ". Group by one of: "
        + ", ".join(DIMENSIONS) + ". Use group_by=month for trends. Filters are lists; leave empty for all. "
        "compare_previous is true unless the user asks for one period only."
    )
    raw = llm.complete_json(system, text, QUERY_SCHEMA)
    return Query(
        metric=raw.get("metric", "revenue"),
        group_by=raw.get("group_by", "region"),
        period=raw.get("period", LATEST_PERIOD),
        filters={dim: list(raw.get(dim) or []) for dim in VALUES},
        chart="line" if raw.get("group_by") == "month" else "bar",
        compare_previous=raw.get("compare_previous", True),
    ).normalised()
