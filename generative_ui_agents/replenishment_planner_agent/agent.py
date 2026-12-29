"""Replenishment planner: next week's orders for one warehouse, on one screen.

    "plan next week"          ─► plan surface: KPIs, order plan, and a card
                                 for every product that needs a decision
    "go to 98%", "keep the ghee spike"
                              ─► settings change; the plan recalculates in
                                 place and the reply says what moved
    per-card decision         ─► order as suggested, a custom quantity, or skip
    Create PO drafts          ─► orders grouped by supplier; big ones need the
                                 category manager (demo: nothing is sent)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import Instruction, llm_instruction, rule_instruction
from inventory import PO_APPROVAL_LIMIT, Z, catalog, inr, plan, spike


class ReplenishmentPlannerAgent:
    title = "Replenishment planner agent (A2UI)"
    greeting = (
        "I plan next week's orders for the Hosur warehouse from the last 28 days of sales. Say *\"plan next week\"*. "
        "Then you can say things like *\"go to 98% service level\"* or *\"keep the ghee spike in the forecast\"*."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if "cat" not in st:
            st.update(cat=catalog(), sl=95, include=set(), live=set(), sid=None)
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That plan is out of date.")
            ctx = act.get("context") or {}
            if act.get("name") == "recalculate":
                ins = Instruction(service_level=_first(ctx.get("sl")) and int(_first(ctx.get("sl"))))
                spikes = set(ctx.get("spikes") or [])
                ins.include_spike = [s for s in spikes if s in st["cat"]]
                ins.exclude_spike = [s for s in st["include"] if s not in spikes]
                return self._apply(session, ins, [])
            if act.get("name") == "create_pos":
                return self._pos(session, ctx.get("items") or [])
            return Turn(reply=f"I don't know how to handle '{act.get('name')}'.")
        text = message or ""
        notes: list[str] = []
        if st["sid"] is None or "plan" in text.lower():
            return self._build(session)
        if llm.is_mock:
            ins = rule_instruction(text, st["cat"])
        else:
            try:
                ins = llm_instruction(llm, text, st["cat"])
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                ins = rule_instruction(text, st["cat"])
        if ins.service_level is None and not ins.include_spike and not ins.exclude_spike:
            return Turn(reply="I can change the service level (90, 95, 98 or 99%) or whether a product's recent spike "
                              "counts in the forecast. What would you like?", notes=notes)
        return self._apply(session, ins, notes)

    # ----------------------------------------------------------- data
    def _plans(self, st: dict):
        return {sid: plan(s, st["sl"], sid in st["include"]) for sid, s in st["cat"].items()}

    def _data(self, st: dict) -> dict:
        plans = self._plans(st)
        st["plans"] = plans
        cat = st["cat"]
        rows, cards = [], []
        for sid, p in plans.items():
            s = cat[sid]
            rows.append({"sku": s.name, "supplier": s.supplier, "demand": f"{p.demand:g}/day",
                         "stock": f"{s.on_hand} + {s.on_order} on order", "cover": f"{p.cover_days:g} d",
                         "rop": str(p.reorder_point), "order": str(p.order) if p.order else "–", "value": inr(p.value)})
            if p.flags:
                cards.append({"sku": sid, "headline": f"**{s.name}** · suggest {p.order} units ({inr(p.value)})",
                              "flags": " · ".join(p.flags), "decision": ["suggested"], "qty": str(p.order)})
        orders = [p for p in plans.values() if p.order]
        risk = sum(1 for p in plans.values() if any(f.startswith("Stockout") for f in p.flags))
        spikes = [sid for sid, s in cat.items() if spike(s)[0]]
        return {
            "kpi": {"skus": f"{len(orders)} of {len(plans)}", "value": inr(sum(p.value for p in orders)),
                    "risk": str(risk), "sl": f"{st['sl']}%"},
            "rows": rows, "cards": cards,
            "settings": {"sl": [str(st["sl"])], "spikes": sorted(st["include"])},
            "spike_options": spikes,
        }

    def _build(self, session: Session) -> Turn:
        st = session.state
        old, sid = st["sid"], session.new_surface_id("plan")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        data = self._data(st)
        spike_opts = [(x, st["cat"][x].name) for x in data["spike_options"]]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Next week's replenishment · Hosur warehouse"),
            b.status_badge("badge", "Draft plan", tone="attention"),
            b.text("sub", "Safety stock covers demand and delivery-time swings at the chosen service level. Orders "
                          "are rounded to case packs and supplier minimums, and capped by shelf life and space.",
                   variant="caption"),
            b.row("kpis", ["k_skus", "k_value", "k_risk", "k_sl"]),
            b.kpi_tile("k_skus", "Products to order", b.path("/kpi/skus")),
            b.kpi_tile("k_value", "Order value", b.path("/kpi/value")),
            b.kpi_tile("k_risk", "Stockout risks", b.path("/kpi/risk")),
            b.kpi_tile("k_sl", "Service level", b.path("/kpi/sl")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Needs a decision", "child": "dec_tab"}, {"title": "Full plan", "child": "rows"},
                {"title": "Settings", "child": "set_tab"}]},
            b.column("dec_tab", ["d_help", "cards", "d_btn"]),
            b.text("d_help", "Products with a stockout risk, a spike, a supplier minimum, a shelf-life or space cap, "
                             "or too much stock. Products without a flag are ordered as planned.", variant="caption"),
            {"id": "cards", "component": "List", "children": {"path": "/cards", "componentId": "c_card"}},
            b.card("c_card", "c_body"),
            b.column("c_body", ["c_head", "c_flags", "c_row"]),
            b.text("c_head", b.path("headline")),
            b.text("c_flags", b.path("flags"), variant="caption"),
            b.row("c_row", ["c_dec", "c_qty"], align="end"),
            b.choice("c_dec", "Decision", "decision", [("suggested", "Order as suggested"), ("custom", "Custom quantity"),
                                                      ("skip", "Skip this week")], chips=True),
            b.text_field("c_qty", "Quantity (for custom)", "qty", variant="number"),
            *b.labelled_button("d_btn", "Create PO drafts", "create_pos", variant="primary",
                               context={"items": b.path("/cards")}, user_message="Created purchase order drafts"),
            b.data_table("rows", [{"key": "sku", "label": "Product"}, {"key": "supplier", "label": "Supplier"},
                                  {"key": "demand", "label": "Demand"}, {"key": "stock", "label": "Stock"},
                                  {"key": "cover", "label": "Cover"}, {"key": "rop", "label": "Reorder point"},
                                  {"key": "order", "label": "Order"}, {"key": "value", "label": "Value"}],
                         b.path("/rows")),
            b.column("set_tab", ["s_sl", "s_spikes", "s_btn"]),
            b.choice("s_sl", "Service level", "/settings/sl", [(str(k), f"{k}%") for k in Z], chips=True),
            b.choice("s_spikes", "Count the recent spike in the forecast for", "/settings/spikes", spike_opts,
                     multiple=True, chips=True),
            *b.labelled_button("s_btn", "Recalculate", "recalculate", context={"sl": b.path("/settings/sl"),
                                                                               "spikes": b.path("/settings/spikes")},
                               user_message="Recalculated the plan"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)]
        k = data["kpi"]
        return Turn(reply=f"Next week: order {k['skus']} products for {k['value']} at {k['sl']} service level. "
                          f"{k['risk']} products are at risk of running out before a delivery can arrive, and "
                          f"{len(data['cards'])} need a decision.", messages=msgs)

    def _apply(self, session: Session, ins: Instruction, notes: list[str]) -> Turn:
        st = session.state
        before = {k: p.order for k, p in self._plans(st).items()}
        before_value = sum(p.value for p in self._plans(st).values())
        if ins.service_level is not None:
            if ins.service_level not in Z:
                return Turn(reply="Service level must be 90, 95, 98 or 99%.")
            st["sl"] = ins.service_level
        st["include"] |= set(ins.include_spike)
        st["include"] -= set(ins.exclude_spike)
        data = self._data(st)
        changed = sorted(((k, p) for k, p in st["plans"].items() if p.order != before[k]),
                         key=lambda kp: -abs(kp[1].order - before[kp[0]]) * st["cat"][kp[0]].unit_cost)
        moved = [f"{st['cat'][k].name} {before[k]} → {p.order}" for k, p in changed[:4]]
        if len(changed) > 4:
            moved.append(f"and {len(changed) - 4} more")
        after_value = sum(p.value for p in st["plans"].values())
        delta = after_value - before_value
        reply = (f"Service level {st['sl']}%"
                 + (f", counting the spike for {', '.join(st['cat'][x].name for x in sorted(st['include']))}"
                    if st["include"] else "") + ". "
                 + (f"Order value {'up' if delta > 0 else 'down'} {inr(abs(delta))}. Biggest changes: " + "; ".join(moved) + "."
                    if moved else "No order quantities changed."))
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], data)], notes=notes)

    def _pos(self, session: Session, items: list) -> Turn:
        st = session.state
        plans, cat = st["plans"], st["cat"]
        qty = {k: p.order for k, p in plans.items()}
        problems = []
        for it in items if isinstance(items, list) else []:
            sid = it.get("sku") if isinstance(it, dict) else None
            if sid not in cat:
                continue
            d = _first(it.get("decision"))
            if d == "skip":
                qty[sid] = 0
            elif d == "custom":
                try:
                    q = int(float(it.get("qty")))
                except (TypeError, ValueError):
                    problems.append(f"{cat[sid].name}: enter a quantity.")
                    continue
                s = cat[sid]
                if q < 0 or (q and (q % s.case_pack or q < s.moq)):
                    problems.append(f"{s.name}: order in cases of {s.case_pack}, at least {s.moq}.")
                elif s.on_hand + s.on_order + q > s.max_units:
                    problems.append(f"{s.name}: only space for {s.max_units - s.on_hand - s.on_order} more.")
                else:
                    qty[sid] = q
        if problems:
            return Turn(reply="Not yet. " + " ".join(problems))
        by_supplier: dict[str, list] = {}
        for sid, q in qty.items():
            if q:
                by_supplier.setdefault(cat[sid].supplier, []).append((sid, q))
        pos = []
        for i, (sup, lines) in enumerate(sorted(by_supplier.items()), 1):
            total = sum(cat[s].unit_cost * q for s, q in lines)
            pos.append({"po": f"PO-DRAFT-{i:02d}", "supplier": sup,
                        "lines": ", ".join(f"{cat[s].name} × {q}" for s, q in lines), "value": inr(total),
                        "approval": "Category manager" if total > PO_APPROVAL_LIMIT else "Planner (you)"})
        old, sid = st.get("po_sid"), session.new_surface_id("pos")
        st["po_sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "pos", "foot"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Purchase order drafts"),
            b.status_badge("badge", "Draft, not sent", tone="attention"),
            b.data_table("pos", [{"key": "po", "label": "Draft"}, {"key": "supplier", "label": "Supplier"},
                                 {"key": "lines", "label": "Lines"}, {"key": "value", "label": "Value"},
                                 {"key": "approval", "label": "Approval"}], b.path("/pos")),
            b.text("foot", f"Orders above {inr(PO_APPROVAL_LIMIT)} per supplier need the category manager. "
                           "Demo: nothing was sent to any supplier.", variant="caption"),
        ]
        total = sum(cat[s].unit_cost * q for s, q in qty.items())
        need = [p["supplier"] for p in pos if p["approval"] != "Planner (you)"]
        return Turn(reply=f"{len(pos)} PO drafts for {inr(total)}."
                          + (f" {', '.join(need)} need{'s' if len(need) == 1 else ''} the category manager." if need else ""),
                    messages=([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, {"pos": pos})])


def _first(v):
    return (v[0] if v else "") if isinstance(v, list) else (v or "")
