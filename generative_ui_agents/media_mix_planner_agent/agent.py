"""Media mix planner: a campaign brief in, a budget split across channels out.

    brief ("₹50 lakh, Diwali launch, goal is trial, 6 weeks")
        ─► plan surface: KPIs, allocation chart, channel table, response
           curves, and sliders to try your own split
    Compare my split ─► your split vs the optimised one, with what it costs
    "optimise for reach" ─► same budget, different goal, updated in place
    Submit           ─► blocks if the split breaks a channel's limits; lists
                        the reviews it needs (brand safety, CMO)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import Brief, llm_brief, rule_brief
from mix import BY_ID, CHANNELS, GOALS, STEP, check, curve_points, lakh, optimise, result, totals

VEGA = "https://vega.github.io/schema/vega-lite/v5.json"


def bar_spec(rows: list[dict]) -> dict:
    return {"$schema": VEGA, "width": "container", "height": 240, "data": {"values": rows},
            "mark": {"type": "bar", "cornerRadiusEnd": 3},
            "encoding": {"y": {"field": "channel", "type": "nominal", "sort": "-x", "title": None},
                         "x": {"field": "lakh", "type": "quantitative", "title": "₹ lakh"},
                         "color": {"field": "plan", "type": "nominal", "title": None,
                                   "scale": {"range": ["#2f5be8", "#b9c4e6"]}},
                         "yOffset": {"field": "plan"},
                         "tooltip": [{"field": "channel"}, {"field": "plan"}, {"field": "lakh", "title": "₹ lakh"}]}}


def curve_spec(points: list[dict], goal: str) -> dict:
    return {"$schema": VEGA, "width": "container", "height": 260, "data": {"values": points},
            "mark": {"type": "line", "point": False},
            "encoding": {"x": {"field": "spend_lakh", "type": "quantitative", "title": "Spend (₹ lakh)"},
                         "y": {"field": "result", "type": "quantitative", "title": GOALS[goal]},
                         "color": {"field": "channel", "type": "nominal", "title": None}}}


class MediaMixPlannerAgent:
    title = "Media mix planner agent (A2UI)"
    greeting = (
        "Give me the campaign brief and I'll split the budget across channels. For example: *\"Plan ₹50 lakh for the "
        "Diwali launch of our millet snack in South India. Goal is trial among 25 to 40 year olds, 6 weeks.\"*"
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That plan is out of date.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name == "compare":
                return self._compare(session, ctx.get("mine") or {})
            if name == "use_optimised":
                st["mine"] = dict(st["best"])
                return self._update(session, "Back to the optimised split.")
            if name == "submit":
                return self._submit(session, ctx.get("mine") or {})
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = message or ""
        notes: list[str] = []
        if st.get("brief") and ("reach" in text.lower() or "trial" in text.lower()) and not any(
                w in text.lower() for w in ("lakh", "crore", "₹", "rs")):
            st["brief"].goal = "reach" if "reach" in text.lower() else "trial"
            st["best"] = optimise(st["brief"].budget, st["brief"].goal)
            st["mine"] = dict(st["best"])
            t = totals(st["best"])
            return self._update(session, f"Re-optimised for {GOALS[st['brief'].goal].lower()}: "
                                         f"{t['trial']:,.0f} first purchases, {t['reach'] / 1e6:.1f} million people reached.")
        if llm.is_mock:
            brief = rule_brief(text)
        else:
            try:
                brief = llm_brief(llm, text)
                if brief.dropped:
                    notes.append("Dropped the budget because the brief doesn't contain the model's figure.")
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                brief = rule_brief(text)
        if not brief.budget:
            return Turn(reply="What's the budget? For example, ₹50 lakh.", notes=notes)
        if not (5e5 <= brief.budget <= 5e7):
            return Turn(reply="This planner handles budgets from ₹5 lakh to ₹5 crore.", notes=notes)
        return self._plan(session, brief, notes)

    # -------------------------------------------------------------- data
    def _shares(self, alloc: dict, budget: float) -> dict:
        return {k: round(100 * v / budget) for k, v in alloc.items()}

    def _data(self, st: dict) -> dict:
        br, best, mine = st["brief"], st["best"], st["mine"]
        tb, tm = totals(best), totals(mine)
        goal = br.goal
        rows = []
        for c in CHANNELS:
            rows.append({"channel": c.name, "plan": "Optimised", "lakh": round(best[c.id] / 1e5, 1)})
            if mine != best:
                rows.append({"channel": c.name, "plan": "Your split", "lakh": round(mine[c.id] / 1e5, 1)})
        table = [{"channel": c.name, "spend": lakh(best[c.id]), "share": f"{best[c.id] / br.budget:.0%}",
                  "limits": f"{c.min_share:.0%}–{c.max_share:.0%}",
                  "result": f"{result(c, best[c.id], goal):,.0f}" if best[c.id] else "–",
                  "note": c.note or "–"} for c in CHANNELS]
        return {
            "kpi": {"budget": lakh(br.budget), "trial": f"{tm['trial']:,.0f}", "reach": f"{tm['reach'] / 1e6:.1f} M",
                    "cpa": f"₹{tm['cpa']:,.0f}", "goal": GOALS[goal]},
            "headline": (f"Optimised for **{GOALS[goal].lower()}**: {tb['trial']:,.0f} first purchases and "
                         f"{tb['reach'] / 1e6:.1f} million people reached, at ₹{tb['cpa']:,.0f} per first purchase."),
            "bar": {"spec": bar_spec(rows)},
            "curves": {"spec": curve_spec(curve_points(goal, br.budget), goal)},
            "table": table,
            "mine": self._shares(mine, br.budget),
            "compare": st.get("compare_text", "Move the sliders, then compare with the optimised split."),
            "checks": [{"kind": "Must fix" if k == "block" else "Needs review", "detail": m}
                       for k, m in check(br.budget, mine)] or [{"kind": "–", "detail": "Nothing to fix"}],
            "status": st.get("status", "Draft"),
        }

    def _plan(self, session: Session, brief: Brief, notes: list[str]) -> Turn:
        st = session.state
        st["brief"] = brief
        st["best"] = optimise(brief.budget, brief.goal)
        st["mine"] = dict(st["best"])
        st["status"] = "Draft"
        st.pop("compare_text", None)
        old, sid = st.get("sid"), session.new_surface_id("mix")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        sliders = [{"id": f"s_{c.id}", "component": "Slider", "label": f"{c.name} (%, {c.min_share:.0%}–{c.max_share:.0%})",
                    "value": b.path(f"/mine/{c.id}"), "min": 0, "max": 50, "steps": 50} for c in CHANNELS]
        title = f"## Media plan: {brief.product or 'campaign'}" + (f", {brief.weeks} weeks" if brief.weeks else "")
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", title),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.row("kpis", ["k_budget", "k_trial", "k_reach", "k_cpa"]),
            b.kpi_tile("k_budget", "Budget", b.path("/kpi/budget")),
            b.kpi_tile("k_trial", "First purchases", b.path("/kpi/trial")),
            b.kpi_tile("k_reach", "People reached", b.path("/kpi/reach")),
            b.kpi_tile("k_cpa", "Cost per first purchase", b.path("/kpi/cpa")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Plan", "child": "plan_tab"}, {"title": "Try your split", "child": "mine_tab"},
                {"title": "Response curves", "child": "curve_tab"}, {"title": "Submit", "child": "sub_tab"}]},
            b.column("plan_tab", ["bar", "table"]),
            b.vega_chart("bar", b.path("/bar/spec"), height=260),
            b.data_table("table", [{"key": "channel", "label": "Channel"}, {"key": "spend", "label": "Spend"},
                                   {"key": "share", "label": "Share"}, {"key": "limits", "label": "Limits"},
                                   {"key": "result", "label": "Expected result"}, {"key": "note", "label": "Note"}],
                         b.path("/table")),
            b.column("mine_tab", ["m_help", *[s["id"] for s in sliders], "m_compare", "m_row"]),
            b.text("m_help", "Set each channel's share of the budget. Shares should add up to 100%.", variant="caption"),
            *sliders,
            b.text("m_compare", b.path("/compare")),
            b.row("m_row", ["m_reset", "m_btn"], justify="end"),
            *b.labelled_button("m_reset", "Back to optimised", "use_optimised", variant="borderless",
                               user_message="Went back to the optimised split"),
            *b.labelled_button("m_btn", "Compare my split", "compare", variant="primary",
                               context={"mine": b.path("/mine")}, user_message="Compared my split"),
            b.column("curve_tab", ["c_help", "curves"]),
            b.text("c_help", "Each extra lakh buys less than the one before. The optimiser keeps adding money where "
                             "the next ₹50,000 buys the most.", variant="caption"),
            b.vega_chart("curves", b.path("/curves/spec"), height=280),
            b.column("sub_tab", ["checks", "sub_btn"]),
            b.data_table("checks", [{"key": "kind", "label": ""}, {"key": "detail", "label": "Check"}], b.path("/checks")),
            *b.labelled_button("sub_btn", "Submit for approval (demo)", "submit", variant="primary",
                               context={"mine": b.path("/mine")}, user_message="Submitted the media plan"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        t = totals(st["best"])
        top = sorted(st["best"].items(), key=lambda kv: -kv[1])[:2]
        return Turn(reply=f"For {lakh(brief.budget)} optimised for {GOALS[brief.goal].lower()}, the biggest shares go to "
                          + " and ".join(f"{BY_ID[k].name} ({lakh(v)})" for k, v in top)
                          + f". Expected: {t['trial']:,.0f} first purchases at ₹{t['cpa']:,.0f} each.",
                    messages=msgs, notes=notes)

    def _update(self, session: Session, reply: str) -> Turn:
        st = session.state
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _from_shares(self, shares: dict) -> dict | str:
        budget = self._budget
        out = {}
        for c in CHANNELS:
            try:
                pct = float(shares.get(c.id, 0))
            except (TypeError, ValueError):
                return "Shares must be numbers."
            out[c.id] = round(pct / 100 * budget / STEP) * STEP
        drift = budget - sum(out.values())
        if abs(drift) <= 2 * STEP:  # rounding to ₹50,000 steps; put the difference in the biggest channel
            big = max(out, key=out.get)
            out[big] += drift
        return out

    def _compare(self, session: Session, shares: dict) -> Turn:
        st = session.state
        self._budget = st["brief"].budget
        mine = self._from_shares(shares)
        if isinstance(mine, str):
            return Turn(reply=mine)
        st["mine"] = mine
        goal = st["brief"].goal
        tb, tm = totals(st["best"]), totals(mine)
        key = "trial" if goal == "trial" else "reach"
        gap = (tm[key] - tb[key]) / tb[key]
        blocks = [m for k, m in check(st["brief"].budget, mine) if k == "block"]
        st["compare_text"] = (f"Your split: {tm['trial']:,.0f} first purchases, {tm['reach'] / 1e6:.1f} M reached, "
                              f"₹{tm['cpa']:,.0f} per first purchase. That's {abs(gap):.1%} "
                              f"{'fewer' if gap < 0 else 'more'} {GOALS[goal].lower()} than the optimised split."
                              + (" " + " ".join(blocks) if blocks else ""))
        return self._update(session, st["compare_text"])

    def _submit(self, session: Session, shares: dict) -> Turn:
        st = session.state
        self._budget = st["brief"].budget
        mine = self._from_shares(shares)
        if isinstance(mine, str):
            return Turn(reply=mine)
        st["mine"] = mine
        problems = check(st["brief"].budget, mine)
        blocks = [m for k, m in problems if k == "block"]
        if blocks:
            return self._update(session, "Fix these first: " + " ".join(blocks))
        reviews = [m for k, m in problems if k == "review"]
        st["status"] = "Submitted (demo)"
        return self._update(session, "Submitted (demo: nothing was booked)."
                            + (" It needs: " + " ".join(reviews) if reviews else ""))
