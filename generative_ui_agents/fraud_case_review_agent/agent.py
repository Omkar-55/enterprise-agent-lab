"""Fraud case review: an alert queue, an explainable case card, and decisions
with a four-eyes rule.

    "show the alert queue" ─► queue surface: alerts by risk, with the top reasons
    Review                 ─► case surface: timeline, score breakdown, the
                              recommended action, and a decision form
    Submit decision        ─► server rules (block reason, four-eyes on releasing
                              High risk, a note to go against the scorecard);
                              the queue updates in place; a suspicious activity
                              report draft opens for mule patterns
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM
from a2ui_kit.server import Session, Turn

from fraud import needs_second_look, ACTIONS, ALERTS, BLOCK_REASONS, band, decide_rules, inr, recommend, score
from narrative import narrative

TONE_ICON = {"High": "🔴", "Medium": "🟠", "Low": "🟢"}
KIND = {"card": "Card payment", "upi_out": "UPI out", "upi_in": "UPI in", "login": "Login"}


class FraudCaseReviewAgent:
    title = "Fraud case review agent (A2UI)"
    greeting = ("Five transaction alerts are waiting. Say *\"show the alert queue\"*. Every score comes from a "
                "points scorecard you can read, and nothing here touches a real account.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if "decisions" not in st:
            st.update(decisions={}, live=set(), queue=None, case=None)
        st["llm"] = llm
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That card is out of date.")
            ctx = act.get("context") or {}
            if act.get("name") == "review":
                return self._case(session, str(ctx.get("alert") or ""))
            if act.get("name") == "decide":
                return self._decide(session, ctx.get("decision") or {})
            return Turn(reply=f"I don't know how to handle '{act.get('name')}'.")
        return self._queue(session)

    def _queue_data(self, st: dict) -> dict:
        items = []
        for a in sorted(ALERTS, key=lambda a: -score(a)[0]):
            s, fired = score(a)
            bd = band(s)
            dec = st["decisions"].get(a.id)
            items.append({
                "alert": a.id,
                "headline": f"{TONE_ICON[bd]} **{a.id}** · {a.customer} · score {s} ({bd})",
                "reasons": " · ".join(r for r, p in sorted(fired, key=lambda x: -x[1])[:3] if p > 0) or "No risk rules fired",
                "status": f"Decided: {ACTIONS[dec]}" if dec else "Open",
            })
        open_n = sum(1 for a in ALERTS if a.id not in st["decisions"])
        return {"items": items, "kpi": {"open": str(open_n), "high": str(sum(
            1 for a in ALERTS if band(score(a)[0]) == "High" and a.id not in st["decisions"]))}}

    def _queue(self, session: Session) -> Turn:
        st = session.state
        old, sid = st["queue"], session.new_surface_id("queue")
        st["queue"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "list"]),
            b.text("hdr", "## Fraud alert queue"),
            b.row("kpis", ["k_open", "k_high"]),
            b.kpi_tile("k_open", "Open alerts", b.path("/kpi/open")),
            b.kpi_tile("k_high", "High risk, open", b.path("/kpi/high")),
            {"id": "list", "component": "List", "children": {"path": "/items", "componentId": "q_card"}},
            b.card("q_card", "q_body"),
            b.row("q_body", ["q_text", "q_side"], align="center", justify="spaceBetween"),
            b.column("q_text", ["q_head", "q_reasons"]),
            b.text("q_head", b.path("headline")),
            b.text("q_reasons", b.path("reasons"), variant="caption"),
            b.column("q_side", ["q_status", "q_btn"], align="end"),
            b.status_badge("q_status", b.path("status")),
            *b.labelled_button("q_btn", "Review", "review", context={"alert": b.path("alert")},
                               user_message="Opened a case"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._queue_data(st))]
        d = self._queue_data(st)
        return Turn(reply=f"{d['kpi']['open']} alerts open, {d['kpi']['high']} of them high risk. Highest first.",
                    messages=msgs)

    def _case(self, session: Session, aid: str) -> Turn:
        st = session.state
        a = next((x for x in ALERTS if x.id == aid), None)
        if a is None:
            return Turn(reply="That alert isn't in the queue.")
        if aid in st["decisions"]:
            return Turn(reply=f"{aid} is already decided: {ACTIONS[st['decisions'][aid]]}.")
        s, fired = score(a)
        bd, rec = band(s), recommend(a)
        old, sid = st["case"], session.new_surface_id("case")
        st["case"], st["case_alert"] = sid, aid
        st["live"].discard(old)
        st["live"].add(sid)
        data = {
            "kpi": {"score": str(s), "band": bd, "rec": ACTIONS[rec] + (" (needs a second look)" if needs_second_look(a) else "")},
            "profile": f"{a.customer} · account {a.account_age_days} days old · usual payment {inr(a.avg_txn)} · "
                       f"home {a.home_city}",
            "timeline": [{"time": t.time, "what": KIND[t.kind], "amount": inr(t.amount) if t.amount else "–",
                          "who": t.counterparty, "note": t.note or "–"} for t in a.txns],
            "rules": [{"rule": r, "points": f"{p:+d}"} for r, p in fired] or [{"rule": "No rules fired", "points": "0"}],
            "decision": {"action": [rec], "reason": [], "note": "", "reviewer": ""},
        }
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "profile", "kpis", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Case {a.id}"),
            b.status_badge("badge", f"{TONE_ICON[bd]} {bd} risk", tone="negative" if bd == "High" else "attention"),
            b.text("profile", b.path("/profile"), variant="caption"),
            b.row("kpis", ["k_score", "k_rec"]),
            b.kpi_tile("k_score", "Risk score (0–100)", b.path("/kpi/score")),
            b.kpi_tile("k_rec", "Scorecard recommends", b.path("/kpi/rec")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Timeline", "child": "timeline"}, {"title": "Why this score", "child": "rules"},
                {"title": "Decide", "child": "d_tab"}]},
            b.data_table("timeline", [{"key": "time", "label": "Time"}, {"key": "what", "label": "Event"},
                                      {"key": "amount", "label": "Amount"}, {"key": "who", "label": "Counterparty"},
                                      {"key": "note", "label": "Note"}], b.path("/timeline")),
            b.data_table("rules", [{"key": "rule", "label": "Rule that fired"}, {"key": "points", "label": "Points"}],
                         b.path("/rules")),
            b.column("d_tab", ["d_help", "d_action", "d_reason", "d_note", "d_rev", "d_btn"]),
            b.text("d_help", "Releasing a High-risk case needs a second reviewer. Going against the scorecard needs a "
                             "note. Demo: no card or account is changed.", variant="caption"),
            b.choice("d_action", "Action", "/decision/action", list(ACTIONS.items()), chips=True,
                     checks=[b.required_check("/decision/action", "Pick an action.")]),
            b.choice("d_reason", "Block reason (for a block)", "/decision/reason", [(r, r) for r in BLOCK_REASONS],
                     chips=True),
            b.text_field("d_note", "Note for the case file", "/decision/note", variant="longText"),
            b.text_field("d_rev", "Second reviewer (four-eyes, for releasing High risk)", "/decision/reviewer"),
            *b.labelled_button("d_btn", "Submit decision", "decide", variant="primary",
                               context={"decision": b.path("/decision")}, user_message="Submitted a decision"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)]
        top = "; ".join(f"{r[0].lower() + r[1:]} ({p:+d})" for r, p in sorted(fired, key=lambda x: -abs(x[1]))[:3])
        return Turn(reply=f"{a.id} scores {s} ({bd})" + (f". Biggest factors: {top}" if top else "") +
                          f". The scorecard recommends: {ACTIONS[rec].lower()}.", messages=msgs)

    def _decide(self, session: Session, dec: dict) -> Turn:
        st = session.state
        a = next(x for x in ALERTS if x.id == st["case_alert"])
        first = lambda v: (v[0] if v else "") if isinstance(v, list) else (v or "")  # noqa: E731
        action, reason = first(dec.get("action")), first(dec.get("reason"))
        note, reviewer = str(dec.get("note") or ""), str(dec.get("reviewer") or "")
        problems = decide_rules(a, action, reason, note, reviewer)
        if problems:
            return Turn(reply="Not yet. " + " ".join(problems))
        st["decisions"][a.id] = action
        msgs = []
        st["live"].discard(st["case"])
        msgs.append(b.delete_surface(st["case"]))
        reply = f"{a.id}: {ACTIONS[action].lower()} (demo)."
        if action == "sar":
            text, source = narrative(st["llm"], a)
            sid = session.new_surface_id("sar")
            st["live"].add(sid)
            data = {"fields": [{"k": "Subject", "v": a.customer}, {"k": "Alert", "v": a.id},
                               {"k": "Pattern", "v": "Many small credits, then one large payment out"},
                               {"k": "Analyst note", "v": note or "–"}],
                    "narrative": text, "source": f"Narrative from {source}"}
            comps = [
                b.card("root", "body"),
                b.column("body", ["hdr", "fields", "n_t", "narr", "src"]),
                b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
                b.text("title", f"## Suspicious activity report draft: {a.id}"),
                b.status_badge("badge", "Draft for the compliance officer", tone="attention"),
                b.data_table("fields", [{"key": "k", "label": ""}, {"key": "v", "label": ""}], b.path("/fields")),
                b.text("n_t", "### Narrative"),
                b.text_field("narr", "Edit before the compliance officer files it", "/narrative", variant="longText"),
                b.text("src", b.path("/source"), variant="caption"),
            ]
            msgs.append(b.create_surface(sid, comps, data))
            reply += " I've drafted the report for the compliance officer; nothing is filed from here."
        if st["queue"] in st["live"]:
            msgs.append(b.update_data_model(st["queue"], self._queue_data(st)))
        return Turn(reply=reply, messages=msgs)
