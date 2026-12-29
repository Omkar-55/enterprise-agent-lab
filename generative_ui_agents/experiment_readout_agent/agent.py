"""Experiment readout: an A/B test turned into a decision screen a product team can act on.

    "Read out the checkout test" ─► decision card (ship, ship with a watch, keep running, stop,
         don't trust), the primary metric with its interval, revenue, guardrails against their
         margins, a sample-ratio check, peeking status, segments with a caution, an interval
         chart, and a readout draft for stakeholders (not sent)
    "Can we ship it now?" ─► why deciding before the planned sample is peeking, with numbers
    "Is it better on mobile?" ─► the segment table, with why one slice will look different by chance
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from a2ui_kit import guard
from intake import EXAMPLE, hold, llm_ask, rule_ask
from stats import EXPERIMENTS, decide, full_size_halfwidth, guardrail_checks, mean_diff, prop_diff, srm


def pts(x: float) -> str:
    return f"{x * 100:+.2f} pts"


def rupees(x: float) -> str:
    return f"{'+' if x >= 0 else '−'}₹{abs(x):.1f}"


def pct(x: float) -> str:
    return f"{x * 100:.2f}%"


class ExperimentReadoutAgent:
    title = "Experiment readout agent (A/B tests, A2UI)"
    greeting = ("I turn A/B test results into a decision, with the checks a careful analyst would run first. Try "
                "*\"Read out the checkout test\"*, *\"How did the pricing test do?\"* or *\"Can we ship the 'buy it again' "
                "row now?\"*")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if action:
            act = action["action"]
            if act.get("surfaceId") != st.get("sid"):
                return Turn(reply="That readout is out of date.")
            name = act.get("name")
            if name == "open":
                return self._open(session, str((act.get("context") or {}).get("key") or ""))
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        notes: list[str] = []
        if llm.is_mock:
            ask = rule_ask(text)
        else:
            try:
                ask = llm_ask(llm, text)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                ask = rule_ask(text)
        if ask.intent and (h := hold(text, ask.intent)):
            return Turn(reply=guard.question(h, EXAMPLE, "I haven't answered yet"), notes=notes)
        exp = ask.experiment or st.get("exp", "")
        if ask.intent == "list" or not ask.intent:
            listing = "; ".join(f"**{e.name}** ({e.owner}, day {e.days_run} of {e.days_planned})" for e in EXPERIMENTS.values())
            return Turn(reply=f"Experiments I can read out: {listing}. Which one?", notes=notes)
        if not exp:
            return Turn(reply="Which experiment? The checkout, pricing or 'buy it again' test.", notes=notes)
        turn = self._open(session, exp)
        if ask.intent == "stop_now":
            turn.reply = self._stop_now(EXPERIMENTS[exp])
        elif ask.intent == "segments":
            turn.reply = self._segments_reply(EXPERIMENTS[exp])
        turn.notes = notes
        return turn

    # ------------------------------------------------------------ replies
    def _stop_now(self, e) -> str:
        d = decide(e)
        done = min(e.a.users, e.b.users) >= e.planned_users
        if d["decision"] == "Don't trust this result":
            return "No: " + d["why"]
        if done:
            return f"It already ran to its planned size, so deciding now isn't peeking. {d['decision']}: {d['why']}"
        c = prop_diff(e.a, e.b)
        return (f"I'd wait. It's day {e.days_run} of {e.days_planned}. Checking every day and stopping the first time p "
                f"dips under 0.05 makes a false win far more likely than 5%. Today the lift is {pts(c['diff'])} "
                f"(interval {pts(c['lo'])} to {pts(c['hi'])}); at full size it narrows to about "
                f"±{full_size_halfwidth(e) * 100:.2f} pts.")

    def _segments_reply(self, e) -> str:
        if not e.segments:
            return f"The {e.name} test wasn't set up with segments, so I can't slice it honestly after the fact."
        return ("The Segments tab has each slice. Treat them as clues, not results: with four slices, one will "
                "look different by chance, and the test wasn't sized for any single slice.")

    # ------------------------------------------------------------ screen
    def _data(self, e) -> dict:
        d = decide(e)
        x2, p_srm = srm(e)
        c = prop_diff(e.a, e.b)
        r = mean_diff(e.a, e.b)
        guards = guardrail_checks(e)
        done = min(e.a.users, e.b.users) >= e.planned_users
        seg_rows = []
        chart_rows = [{"slice": "All users", "diff": round(c["diff"] * 100, 3), "lo": round(c["lo"] * 100, 3),
                       "hi": round(c["hi"] * 100, 3)}]
        for name, (sa, sb) in e.segments.items():
            s = prop_diff(sa, sb)
            seg_rows.append({"slice": name, "a": pct(s["a"]), "b": pct(s["b"]), "diff": pts(s["diff"]),
                             "ci": f"{pts(s['lo'])} to {pts(s['hi'])}"})
            chart_rows.append({"slice": name, "diff": round(s["diff"] * 100, 3), "lo": round(s["lo"] * 100, 3),
                               "hi": round(s["hi"] * 100, 3)})
        spec = {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "data": {"values": chart_rows},
                "title": "Conversion difference, B minus A (points, 95% interval)",
                "layer": [{"mark": {"type": "rule", "strokeWidth": 2}, "encoding": {
                              "y": {"field": "slice", "type": "nominal", "sort": None, "title": None},
                              "x": {"field": "lo", "type": "quantitative", "title": "points"}, "x2": {"field": "hi"}}},
                          {"mark": {"type": "point", "filled": True, "size": 70},
                           "encoding": {"y": {"field": "slice", "type": "nominal", "sort": None},
                                        "x": {"field": "diff", "type": "quantitative"}}},
                          {"mark": {"type": "rule", "strokeDash": [4, 4]}, "encoding": {"x": {"datum": 0}}}]}
        verdict = {"ok": "Inside margin", "unclear": "Can't rule out harm", "harmed": "Worse than margin"}
        return {
            "decision": d["decision"], "why": d["why"],
            "kpi": {"conv": f"{pct(c['a'])} → {pct(c['b'])}", "lift": f"{pts(c['diff'])} ({c['rel'] * 100:+.1f}%)",
                    "ci": f"{pts(c['lo'])} to {pts(c['hi'])}", "p": f"{c['p']:.4f}",
                    "sample": f"{min(e.a.users, e.b.users):,} of {e.planned_users:,}",
                    "days": f"Day {e.days_run} of {e.days_planned}"},
            "metrics": [
                {"metric": "Order conversion (primary)", "a": pct(c["a"]), "b": pct(c["b"]), "diff": pts(c["diff"]),
                 "ci": f"{pts(c['lo'])} to {pts(c['hi'])}", "p": f"{c['p']:.4f}"},
                {"metric": "Revenue per user", "a": f"₹{r['a']:.0f}", "b": f"₹{r['b']:.0f}", "diff": rupees(r["diff"]),
                 "ci": f"{rupees(r['lo'])} to {rupees(r['hi'])}", "p": f"{r['p']:.4f}"}],
            "guards": [{"name": g["name"], "a": f"{g['a']:g}{' ms' if g['unit'] == 'ms' else '%'}",
                        "b": f"{g['b']:g}{' ms' if g['unit'] == 'ms' else '%'}",
                        "margin": f"+{g['margin']:g}{' ms' if g['unit'] == 'ms' else ' pts'}",
                        "worst": f"{g['worst']:+.1f}{' ms' if g['unit'] == 'ms' else ' pts'}" if g["unit"] == "ms" else f"{g['worst']:+.2f} pts",
                        "state": verdict[g["state"]]} for g in guards],
            "checks": [
                {"line": f"**Sample ratio:** {e.a.users:,} vs {e.b.users:,} users, planned {round((1 - e.split) * 100)}/"
                         f"{round(e.split * 100)}; chi-square p " + (f"= {p_srm:.2f} " if p_srm >= 0.001 else "< 0.001 ")
                         + ("(fine)" if p_srm >= 0.001 else "(**mismatch: don't trust the metrics**)")},
                {"line": f"**Sample size:** {min(e.a.users, e.b.users):,} of {e.planned_users:,} planned users per arm, day "
                         f"{e.days_run} of {e.days_planned} " + ("(complete)" if done else "(**not complete: don't decide yet**)")},
                {"line": "**Segments:** shown for understanding only; the test wasn't sized for any one slice"},
                {"line": "**Guardrails:** each must stay inside its margin at the worst end of its 95% interval"}],
            "segments": seg_rows or [{"slice": "No segments were planned for this test", "a": "", "b": "", "diff": "", "ci": ""}],
            "chart": spec,
            "readout": self._readout(e, d, c, r, guards),
        }

    def _readout(self, e, d, c, r, guards) -> str:
        lines = [f"**{e.name}: readout** (draft for the product review; not sent)",
                 f"Hypothesis: {e.hypothesis}",
                 f"**Decision: {d['decision']}.** {d['why']}",
                 f"- Order conversion: {pct(c['a'])} → {pct(c['b'])}, {pts(c['diff'])} (95% CI {pts(c['lo'])} to {pts(c['hi'])}).",
                 f"- Revenue per user: ₹{r['a']:.0f} → ₹{r['b']:.0f} (95% CI {rupees(r['lo'])} to {rupees(r['hi'])}).",
                 "- Guardrails: " + "; ".join(f"{g['name']} {g['state']}" for g in guards) + "."]
        return "\n\n".join(lines[:3]) + "\n\n" + "\n".join(lines[3:])

    def _open(self, session: Session, key: str) -> Turn:
        st = session.state
        if key not in EXPERIMENTS:
            return Turn(reply="I don't have that experiment.")
        e = EXPERIMENTS[key]
        d = decide(e)
        old, sid = st.get("sid"), session.new_surface_id("exp")
        st.update(sid=sid, exp=key)
        tone = d["tone"] if d["tone"] in ("positive", "negative", "attention") else "neutral"
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "hyp", "dec", "kpis", "pick", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {e.name} · A/B test"),
            b.status_badge("badge", b.path("/decision"), tone=tone),
            b.text("hyp", f"{e.hypothesis} Owner: {e.owner}.", variant="caption"),
            b.card("dec", "dec_body"),
            b.column("dec_body", ["dec_head", "dec_why"]),
            b.text("dec_head", b.fmt("### Decision: ${/decision}")),
            b.text("dec_why", b.path("/why")),
            b.row("kpis", ["k_conv", "k_lift", "k_p", "k_n"]),
            b.kpi_tile("k_conv", "Conversion, A → B", b.path("/kpi/conv")),
            b.kpi_tile("k_lift", "Difference", b.path("/kpi/lift"), b.path("/kpi/ci")),
            b.kpi_tile("k_p", "p-value", b.path("/kpi/p")),
            b.kpi_tile("k_n", "Users per arm", b.path("/kpi/sample"), b.path("/kpi/days")),
            b.row("pick", ["pick_label", *[f"open_{k}" for k in EXPERIMENTS if k != key]], align="center"),
            b.text("pick_label", "Other tests:", variant="caption"),
            *[c for k, x in EXPERIMENTS.items() if k != key
              for c in b.labelled_button(f"open_{k}", x.name, "open", context={"key": k}, variant="borderless")],
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Metrics", "child": "metrics"}, {"title": "Guardrails", "child": "guards"},
                {"title": "Checks", "child": "checks"}, {"title": "Segments", "child": "seg_col"},
                {"title": "Interval chart", "child": "chart"}, {"title": "Readout draft", "child": "readout"}]},
            b.data_table("metrics", [{"key": "metric", "label": "Metric"}, {"key": "a", "label": "A"}, {"key": "b", "label": "B"},
                                     {"key": "diff", "label": "B − A"}, {"key": "ci", "label": "95% interval"},
                                     {"key": "p", "label": "p"}], b.path("/metrics")),
            b.data_table("guards", [{"key": "name", "label": "Guardrail"}, {"key": "a", "label": "A"}, {"key": "b", "label": "B"},
                                    {"key": "margin", "label": "Allowed worse by"}, {"key": "worst", "label": "Worst case"},
                                    {"key": "state", "label": "Verdict"}], b.path("/guards")),
            {"id": "checks", "component": "List", "children": {"path": "/checks", "componentId": "chk"}},
            b.text("chk", b.path("line")),
            b.column("seg_col", ["seg_note", "segments"]),
            b.text("seg_note", "Clues, not results: with several slices, one will look different by chance.", variant="caption"),
            b.data_table("segments", [{"key": "slice", "label": "Slice"}, {"key": "a", "label": "A"}, {"key": "b", "label": "B"},
                                      {"key": "diff", "label": "B − A"}, {"key": "ci", "label": "95% interval"}],
                         b.path("/segments")),
            b.vega_chart("chart", b.path("/chart"), height=260),
            b.text("readout", b.path("/readout")),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(e))]
        return Turn(reply=f"**{e.name}: {d['decision']}.** {d['why']}", messages=msgs)
