"""Sales insights agent: questions in, a small live dashboard out.

Each question creates a new A2UI surface with KPI tiles, a narrative, a chart
and a table (in tabs), and a filter panel. Changing filters and pressing
"Update" sends an A2UI `action`; the agent re-runs the query and answers with
`updateDataModel` plus an `updateComponents` for the few components whose
static properties change. The layout itself is never re-sent.

Numbers always come from `semantic.py`. The model (if any) only plans the query.
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from planner import llm_query, rule_query
from semantic import DIMENSIONS, METRICS, VALUES, Query, Result, fmt, fmt_change, period_label, previous, run

PERIOD_OPTIONS = ["2026", "2026-H1", "2026-H2", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4", "2025"]


class SalesInsightsAgent:
    title = "Sales insights agent (A2UI)"
    greeting = (
        "Ask me about sales for our consumer goods business across India (Jan 2025 to Dec 2026). I answer with a small "
        "dashboard you can filter. Try *\"How did revenue do by region last quarter?\"* or "
        "*\"Quick commerce trend this year\"*."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        if action:
            return self._on_action(session, action["action"])
        notes: list[str] = []
        if llm.is_mock:
            q = rule_query(message or "")
        else:
            try:
                q = llm_query(llm, message or "")
            except LLMError as exc:
                notes.append(f"LLM planner failed, used rules instead: {exc}")
                q = rule_query(message or "")
        res = run(q)
        sid = session.new_surface_id("insight")
        session.state.setdefault("queries", {})[sid] = res.query
        return Turn(reply=self._headline(res), messages=self._surface(sid, res), notes=notes)

    # ---------------------------------------------------------------- actions
    def _on_action(self, session: Session, act: dict) -> Turn:
        sid = act.get("surfaceId")
        known = session.state.get("queries", {})
        if sid not in known:
            return Turn(reply="I can't find that dashboard any more. Ask the question again.")
        if act.get("name") != "apply_filters":
            return Turn(reply=f"I don't know how to handle '{act.get('name')}'.")
        ctx = act.get("context", {}).get("query") or {}
        first = lambda k, d: (ctx.get(k) or [d])[0]  # noqa: E731 - ChoicePicker values are lists
        q = Query(metric=first("metric", "revenue"), group_by=first("group_by", "region"),
                  period=first("period", "2026-Q4"),
                  filters={dim: list(ctx.get(dim) or []) for dim in VALUES},
                  compare_previous=True)
        res = run(q)
        known[sid] = res.query
        msgs = [
            b.update_components(sid, self._dynamic_components(res)),
            b.update_data_model(sid, self._data(res)),
        ]
        return Turn(reply=self._headline(res), messages=msgs, notes=["Filters applied with updateDataModel; layout unchanged."])

    # --------------------------------------------------------------- surface
    def _surface(self, sid: str, res: Result) -> list[dict]:
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "insight", "tabs", "filters"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.row("kpis", ["k_total", "k_top", "k_low"]),
            b.text("insight", b.path("/insight")),
            {"id": "tabs", "component": "Tabs",
             "tabs": [{"title": "Chart", "child": "chart"}, {"title": "Table", "child": "table"}]},
            b.vega_chart("chart", b.path("/chart/spec"), height=300),
            # Filter panel: every control binds to /query; "Update" sends it back as action context.
            b.card("filters", "filters_body"),
            b.column("filters_body", ["filters_title", "f_row1", "f_region", "f_channel", "f_category", "f_actions"]),
            b.text("filters_title", "### Explore"),
            b.row("f_row1", ["f_metric", "f_view", "f_period"]),
            b.choice("f_metric", "Metric", "/query/metric", list(METRICS.items()),
                     checks=[b.required_check("/query/metric", "Pick a metric.")]),
            b.choice("f_view", "View by", "/query/group_by", list(DIMENSIONS.items()),
                     checks=[b.required_check("/query/group_by", "Pick a view.")]),
            b.choice("f_period", "Period", "/query/period", [(p, period_label(p)) for p in PERIOD_OPTIONS],
                     checks=[b.required_check("/query/period", "Pick a period.")]),
            b.choice("f_region", "Region (none = all)", "/query/region", [(v, v) for v in VALUES["region"]],
                     multiple=True, chips=True),
            b.choice("f_channel", "Channel (none = all)", "/query/channel", [(v, v) for v in VALUES["channel"]],
                     multiple=True, chips=True),
            b.choice("f_category", "Category (none = all)", "/query/category", [(v, v) for v in VALUES["category"]],
                     multiple=True, chips=True),
            b.row("f_actions", ["apply"], justify="end"),
            *b.labelled_button("apply", "Update", "apply_filters", variant="primary",
                               context={"query": b.path("/query")}, user_message="Updated the filters"),
            *self._dynamic_components(res),
        ]
        return [b.create_surface(sid, comps, self._data(res))]

    def _dynamic_components(self, res: Result) -> list[dict]:
        """Components whose static props depend on the query (sent again on filter changes)."""
        q = res.query
        fmt_kind = {"revenue": "currency", "units": "number"}.get(q.metric, "percent")
        trend = None
        if res.previous_total is not None:
            trend = "up" if res.total > res.previous_total else "down" if res.total < res.previous_total else "flat"
        cols = [{"key": "label", "label": DIMENSIONS[q.group_by]},
                {"key": "value", "label": METRICS[q.metric], "format": fmt_kind}]
        if any(g["previous"] is not None for g in res.groups):
            cols += [{"key": "previous", "label": f"{METRICS[q.metric]} ({period_label(previous(q.period) or '')})",
                      "format": fmt_kind},
                     {"key": "change", "label": "Change"}]
        return [
            b.text("title", b.path("/title")),
            b.status_badge("badge", b.path("/period_label"), tone="neutral"),
            b.kpi_tile("k_total", b.path("/kpi/total_label"), b.path("/kpi/total"), b.path("/kpi/delta"), trend=trend),
            b.kpi_tile("k_top", b.path("/kpi/top_label"), b.path("/kpi/top_value"), b.path("/kpi/top_delta")),
            b.kpi_tile("k_low", b.path("/kpi/low_label"), b.path("/kpi/low_value"), b.path("/kpi/low_delta")),
            b.data_table("table", cols, b.path("/table/rows")),
        ]

    def _data(self, res: Result) -> dict:
        q = res.query
        prev = previous(q.period)
        groups = res.groups
        top = groups[0] if groups else None
        low = groups[-1] if len(groups) > 1 else None
        if q.group_by == "month" and groups:
            top = max(groups, key=lambda g: g["value"])
            low = min(groups, key=lambda g: g["value"])
        scope = self._scope(q)
        return {
            "title": f"## {METRICS[q.metric]} by {DIMENSIONS[q.group_by].lower()}" + (f" · {scope}" if scope else ""),
            "period_label": period_label(q.period),
            "query": {"metric": [q.metric], "group_by": [q.group_by], "period": [q.period], **q.filters},
            "kpi": {
                "total_label": f"Total {METRICS[q.metric].lower()}" if not q.metric.endswith("_pct") else METRICS[q.metric],
                "total": fmt(q.metric, res.total),
                "delta": (f"{fmt_change(q.metric, _chg(res.total, res.previous_total, q.metric))} vs {period_label(prev)}"
                          if res.previous_total is not None and prev else "No comparison period"),
                "top_label": f"{'Peak' if q.group_by == 'month' else 'Top'}: {top['label']}" if top else "Top",
                "top_value": fmt(q.metric, top["value"]) if top else "–",
                "top_delta": fmt_change(q.metric, top["change_pct"]) if top else "",
                "low_label": f"{'Lowest' if q.group_by == 'month' else 'Bottom'}: {low['label']}" if low else "Bottom",
                "low_value": fmt(q.metric, low["value"]) if low else "–",
                "low_delta": fmt_change(q.metric, low["change_pct"]) if low else "",
            },
            "insight": self._insight(res),
            "chart": {"spec": self._vega(res)},
            "table": {"rows": [{"label": g["label"], "value": round(g["value"], 1),
                                "previous": round(g["previous"], 1) if g["previous"] is not None else None,
                                "change": fmt_change(q.metric, g["change_pct"])} for g in groups]},
        }

    def _scope(self, q: Query) -> str:
        parts = [", ".join(v) for v in q.filters.values() if v]
        return " · ".join(parts)

    def _headline(self, res: Result) -> str:
        q = res.query
        line = f"**{METRICS[q.metric]}** for {period_label(q.period)}: **{fmt(q.metric, res.total)}**"
        if res.previous_total is not None:
            line += f" ({fmt_change(q.metric, _chg(res.total, res.previous_total, q.metric))} vs {period_label(previous(q.period))})"
        return line + "."

    def _insight(self, res: Result) -> str:
        """Narrative built from computed numbers only, so it can't contradict the chart."""
        q, gs = res.query, res.groups
        if not gs:
            return "No data matches these filters."
        bits: list[str] = []
        if q.group_by == "month":
            peak = max(gs, key=lambda g: g["value"])
            low = min(gs, key=lambda g: g["value"])
            bits.append(f"Peak month was **{peak['label']}** at {fmt(q.metric, peak['value'])}; "
                        f"lowest was {low['label']} at {fmt(q.metric, low['value'])}.")
        else:
            top = gs[0]
            if q.metric in ("revenue", "units") and res.total:
                bits.append(f"**{top['label']}** leads with {fmt(q.metric, top['value'])} "
                            f"({100 * top['value'] / res.total:.0f}% of the total).")
            else:
                bits.append(f"**{top['label']}** is highest at {fmt(q.metric, top['value'])}.")
        movers = [g for g in gs if g["change_pct"] is not None]
        if movers and q.group_by != "month":
            up = max(movers, key=lambda g: g["change_pct"])
            down = min(movers, key=lambda g: g["change_pct"])
            pct = q.metric.endswith("_pct")
            if up["change_pct"] > 0:
                word = "Biggest improvement" if pct else "Fastest growth"
                bits.append(f"{word}: **{up['label']}** ({fmt_change(q.metric, up['change_pct'])} year on year).")
            if down["change_pct"] < 0 and down is not up:
                bits.append(f"Watch **{down['label']}** ({fmt_change(q.metric, down['change_pct'])}).")
        if q.metric == "target_attainment_pct":
            below = [g["label"] for g in gs if g["value"] < 100]
            bits.append("Below target: " + ", ".join(below) + "." if below else "Every segment is at or above target.")
        return " ".join(bits)

    def _vega(self, res: Result) -> dict:
        q = res.query
        scale, unit = {"revenue": (1e7, "₹ Cr"), "units": (1e5, "lakh units")}.get(q.metric, (1, "%"))
        cur_label, prev_label = period_label(q.period), period_label(previous(q.period) or "")
        values = []
        for g in res.groups:
            values.append({"label": g["label"], "period": cur_label, "value": round(g["value"] / scale, 2)})
            if g["previous"] is not None:
                values.append({"label": g["label"], "period": prev_label, "value": round(g["previous"] / scale, 2)})
        order = [g["label"] for g in res.groups]
        color = {"field": "period", "type": "nominal", "title": None,
                 "scale": {"domain": [cur_label, prev_label], "range": ["#2f5bea", "#b8c4e6"]}}
        spec = {
            "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
            "data": {"values": values},
            "encoding": {
                "x": {"field": "label", "type": "nominal" if q.chart == "bar" else "ordinal", "sort": order,
                      "title": None, "axis": {"labelAngle": 0}},
                "y": {"field": "value", "type": "quantitative", "title": unit},
                "color": color,
                "tooltip": [{"field": "label"}, {"field": "period"}, {"field": "value", "title": unit}],
            },
        }
        if q.chart == "line":
            spec["mark"] = {"type": "line", "point": True}
        else:
            spec["mark"] = {"type": "bar", "cornerRadiusEnd": 3}
            spec["encoding"]["xOffset"] = {"field": "period", "sort": [cur_label, prev_label]}
        return spec


def _chg(v: float, p: float | None, metric: str) -> float | None:
    if p in (None, 0):
        return None
    return v - p if metric.endswith("_pct") else 100 * (v - p) / p
