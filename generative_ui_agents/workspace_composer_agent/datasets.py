"""Data the composer may show, for a quick-commerce operations team (fictional).

The model sees each dataset's path and field list, never raw rows it could
copy into the UI. Components bind to these paths, so numbers always come from
the data model, not from the model's text.
"""

from __future__ import annotations

import copy
import random

DATASETS = {
    "/data/kpis": {
        "description": "Today's headline numbers (object).",
        "fields": {"orders_today": "number", "on_time_pct": "number", "avg_delivery_min": "number",
                   "open_escalations": "number", "orders_label": "string", "on_time_label": "string",
                   "delivery_label": "string", "escalations_label": "string"},
    },
    "/data/escalations": {
        "description": "Open customer escalations (list of rows), newest first.",
        "fields": {"id": "string", "store": "string", "issue": "string", "age_min": "number", "owner": "string",
                   "priority": "string"},
    },
    "/data/stores": {
        "description": "Dark stores and their status today (list of rows).",
        "fields": {"store": "string", "city": "string", "orders": "number", "on_time_pct": "number",
                   "riders_active": "number", "stockouts": "number"},
    },
    "/data/orders_by_hour": {
        "description": "Orders per hour today (list of rows) for charts.",
        "fields": {"hour": "string", "orders": "number"},
    },
    "/data/charts/orders_by_hour": {
        "description": "Ready-made Vega-Lite bar chart of orders per hour. Bind a VegaChart spec to it.",
        "fields": {},
    },
    "/data/charts/store_on_time": {
        "description": "Ready-made Vega-Lite bar chart of on-time % by store. Bind a VegaChart spec to it.",
        "fields": {},
    },
    "/data/oncall": {
        "description": "Who is on call (object).",
        "fields": {"name": "string", "team": "string", "phone_masked": "string"},
    },
}

ACTIONS = {
    "refresh_data": "Reload all datasets.",
    "page_oncall": "Page the on-call person (asks for confirmation; demo sends nothing).",
    "export_csv": "Prepare a CSV of a list dataset. Context: {\"dataset\": \"/data/...\"}.",
    "assign_escalation": "Assign an escalation to me. Context: {\"id\": <escalation id path>}.",
}

_BASE = {
    "kpis": {"orders_today": 18420, "on_time_pct": 91.4, "avg_delivery_min": 14.2, "open_escalations": 7},
    "escalations": [
        {"id": "ESC-3391", "store": "HSR-02", "issue": "Missing items, repeat customer", "age_min": 42, "owner": "Unassigned", "priority": "High"},
        {"id": "ESC-3390", "store": "KOR-01", "issue": "Rider unreachable, order late 35 min", "age_min": 51, "owner": "Divya", "priority": "High"},
        {"id": "ESC-3387", "store": "WHF-03", "issue": "Wrong substitution (milk brand)", "age_min": 77, "owner": "Unassigned", "priority": "Medium"},
        {"id": "ESC-3384", "store": "HSR-02", "issue": "Damaged eggs, refund requested", "age_min": 95, "owner": "Karan", "priority": "Medium"},
        {"id": "ESC-3380", "store": "IND-04", "issue": "Payment debited, order not created", "age_min": 130, "owner": "Unassigned", "priority": "High"},
    ],
    "stores": [
        {"store": "HSR-02", "city": "Bengaluru", "orders": 2410, "on_time_pct": 86.0, "riders_active": 38, "stockouts": 14},
        {"store": "KOR-01", "city": "Bengaluru", "orders": 2980, "on_time_pct": 93.5, "riders_active": 44, "stockouts": 6},
        {"store": "IND-04", "city": "Bengaluru", "orders": 2205, "on_time_pct": 94.1, "riders_active": 31, "stockouts": 4},
        {"store": "WHF-03", "city": "Bengaluru", "orders": 1870, "on_time_pct": 89.2, "riders_active": 27, "stockouts": 9},
        {"store": "BAN-07", "city": "Mumbai", "orders": 3120, "on_time_pct": 92.8, "riders_active": 47, "stockouts": 5},
    ],
    "orders_by_hour": [{"hour": f"{h:02d}:00", "orders": n} for h, n in
                       zip(range(6, 23), [210, 640, 1120, 1380, 1190, 980, 1040, 1210, 990, 870, 930, 1180,
                                          1650, 1890, 1720, 1240, 760])],
    "oncall": {"name": "Meera S.", "team": "Store Ops", "phone_masked": "+91 98•••••410"},
}


def snapshot(jitter: bool = False, seed: int | None = None) -> dict:
    d = copy.deepcopy(_BASE)
    if jitter:
        rnd = random.Random(seed)
        d["kpis"]["orders_today"] += rnd.randint(40, 260)
        d["kpis"]["on_time_pct"] = round(d["kpis"]["on_time_pct"] + rnd.uniform(-0.8, 0.8), 1)
        for row in d["escalations"]:
            row["age_min"] += 5
    k = d["kpis"]
    k.update(orders_label=f"{k['orders_today']:,}", on_time_label=f"{k['on_time_pct']:.1f}%",
             delivery_label=f"{k['avg_delivery_min']:.1f} min", escalations_label=str(len(d["escalations"])))
    k["open_escalations"] = len(d["escalations"])
    d["charts"] = {
        "orders_by_hour": _bar(d["orders_by_hour"], "hour", "orders", "Orders"),
        "store_on_time": _bar(d["stores"], "store", "on_time_pct", "On time %"),
    }
    return d


def _bar(rows: list[dict], x: str, y: str, title: str) -> dict:
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "data": {"values": rows},
        "mark": {"type": "bar", "cornerRadiusEnd": 3, "color": "#2f5bea"},
        "encoding": {"x": {"field": x, "type": "ordinal", "title": None, "axis": {"labelAngle": 0}},
                     "y": {"field": y, "type": "quantitative", "title": title},
                     "tooltip": [{"field": x}, {"field": y, "title": title}]},
    }


def describe() -> str:
    lines = []
    for p, spec in DATASETS.items():
        fields = ", ".join(f"{k} ({v})" for k, v in spec["fields"].items())
        lines.append(f"- {p}: {spec['description']}" + (f" Fields: {fields}" if fields else ""))
    lines.append("\nAllowed button actions (event names), nothing else:")
    lines += [f"- {k}: {v}" for k, v in ACTIONS.items()]
    return "\n".join(lines)
