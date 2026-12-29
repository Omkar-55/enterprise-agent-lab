"""Procurement quote comparison: five quotes in five shapes, one decision screen.

    "compare the quotes" ─► read each quote (model or rules), ground the
                            model's numbers in the quote text, price every
                            quote like for like, check it against the RFQ
                            and the vendor master, score it
    Weights sliders      ─► Re-score updates the ranking in place
    Prepare award        ─► policy checks (compliance, three-quote rule,
                            justification, budget, approval chain), then an
                            award draft with the messages to other vendors
"""

from __future__ import annotations

from datetime import timedelta

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from extract import llm_extract, rule_extract
from procurement import (DEFAULT_WEIGHTS, QUOTES, RFQ, TODAY, VENDORS, award_rules, evaluate, inr, landed_cost,
                         score)

FIELD_LABEL = {"unit_price": "unit price", "total_price": "total price", "ram_gb": "RAM", "warranty_years": "warranty",
               "delivery_days": "delivery", "advance_pct": "advance", "credit_days": "credit days",
               "valid_until": "validity", "gst_included": "GST", "currency": "currency"}


def terms(q) -> str:
    if q.advance_pct and q.advance_pct >= 100:
        return "100% advance"
    if q.advance_pct:
        return f"{q.advance_pct}% advance, rest on delivery" if not q.credit_days else \
            f"{q.advance_pct}% advance, rest in {q.credit_days} days"
    return f"{q.credit_days} days credit" if q.credit_days else "On delivery"


class ProcurementQuoteAgent:
    title = "Procurement quote agent (A2UI)"
    greeting = (
        f"Five vendors have replied to **{RFQ['id']}: {RFQ['title']}**, each in a different format. "
        "Say *\"compare the quotes\"* and I'll put them side by side on a like-for-like cost."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            return self._on_action(session, action["action"])
        return self._compare(session, llm)

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") not in st["live"]:
            return Turn(reply="That screen is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        if name == "rescore":
            return self._rescore(session, ctx.get("weights") or {}, ctx.get("award"))
        if name == "prepare_award":
            return self._award(session, ctx.get("award") or {})
        if name == "submit_award":
            return self._submit(session)
        return Turn(reply=f"I don't know how to handle '{name}'.")

    # ------------------------------------------------------------ compare
    def _read(self, llm: LLM, notes: list[str]) -> dict:
        quotes = {}
        for vendor, text in QUOTES.items():
            if llm.is_mock:
                quotes[vendor] = rule_extract(vendor, text, TODAY)
                continue
            try:
                q = llm_extract(llm, vendor, text, TODAY)
                if q.dropped:
                    notes.append(f"{VENDORS[vendor]['name']}: dropped {', '.join(q.dropped)} "
                                 "because the quote text doesn't contain the model's value")
                quotes[vendor] = q
            except LLMError as exc:
                notes.append(f"{VENDORS[vendor]['name']}: model failed ({exc}); read with rules instead")
                quotes[vendor] = rule_extract(vendor, text, TODAY)
        return quotes

    def _data(self, st: dict) -> dict:
        quotes, weights = st["quotes"], st["weights"]
        ranked = score([evaluate(q) for q in quotes.values()], quotes, weights)
        st["ranked"] = ranked
        compliant = [e for e in ranked if e.compliant]
        rows, cards = [], []
        for e in ranked:
            q, v = quotes[e.vendor], VENDORS[e.vendor]
            failing = [n for n, s, _ in e.checks if s != "pass"]
            status = "✅ Meets RFQ" if e.compliant else "❌ " + ", ".join(failing)
            rows.append({"rank": str(e.rank), "vendor": v["name"], "landed": inr(e.landed_inr),
                         "unit": inr(e.unit_inr), "delivery": f"{q.delivery_days} days" if q.delivery_days else "–",
                         "warranty": f"{q.warranty_years} yr" if q.warranty_years is not None else "–",
                         "terms": terms(q), "score": f"{e.score:.1f}" if e.compliant else "–", "status": status})
            _, _, steps = landed_cost(q)
            cards.append({
                "headline": f"**{v['name']}** · {inr(e.landed_inr)} landed · rating {v['rating'] or 'none'}",
                "status": "Meets RFQ" if e.compliant else "Doesn't meet RFQ",
                "checks": [{"check": n, "result": {"pass": "✅", "fail": "❌", "missing": "❓"}[s], "detail": d}
                           for n, s, d in e.checks],
                "build": "Cost build-up: " + " → ".join(steps),
                "source": f"Read by {q.source}" + (f"; dropped as ungrounded: "
                                                    f"{', '.join(FIELD_LABEL.get(f, f) for f in q.dropped)}"
                                                    if q.dropped else ""),
                "quote": QUOTES[e.vendor],
            })
        top = compliant[0].vendor if compliant else ""
        return {
            "kpi": {"received": str(len(ranked)), "compliant": f"{len(compliant)} of {len(ranked)}",
                    "best": inr(compliant[0].landed_inr) if compliant else "–", "budget": inr(RFQ["budget_inr"])},
            "rows": rows, "cards": cards, "weights": weights,
            "award": {"vendor": [top] if top else [], "justification": ""},
            "headline": (f"**Recommended: {VENDORS[top]['name']}** at {inr(compliant[0].landed_inr)} landed, "
                         f"top score with your weights." if top else "No quote meets the RFQ."),
        }

    def _compare(self, session: Session, llm: LLM) -> Turn:
        st = session.state
        notes: list[str] = []
        st["quotes"] = self._read(llm, notes)
        st.setdefault("weights", dict(DEFAULT_WEIGHTS))
        old, sid = st.get("compare"), session.new_surface_id("compare")
        st["compare"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        sliders = [{"id": f"w_{k}", "component": "Slider", "label": label, "value": b.path(f"/weights/{k}"),
                    "min": 0, "max": 100, "steps": 20}
                   for k, label in [("price", "Landed cost"), ("delivery", "Delivery speed"),
                                    ("warranty", "Warranty"), ("rating", "Vendor rating")]]
        vendor_opts = [(k, v["name"]) for k, v in VENDORS.items()]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "rfq", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {RFQ['id']}: quote comparison"),
            b.status_badge("badge", "Draft, not awarded", tone="attention"),
            b.text("rfq", f"{RFQ['title']}. Needs {RFQ['min_ram_gb']} GB RAM, {RFQ['min_warranty_years']}-year "
                          f"warranty, delivery by {RFQ['need_by']:%d %b %Y}.", variant="caption"),
            b.row("kpis", ["k_recv", "k_ok", "k_best", "k_budget"]),
            b.kpi_tile("k_recv", "Quotes received", b.path("/kpi/received")),
            b.kpi_tile("k_ok", "Meet the RFQ", b.path("/kpi/compliant")),
            b.kpi_tile("k_best", "Best compliant, landed", b.path("/kpi/best")),
            b.kpi_tile("k_budget", "Budget", b.path("/kpi/budget")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Ranking", "child": "rank_tab"}, {"title": "Checks per vendor", "child": "cards"},
                {"title": "Weights", "child": "w_tab"}, {"title": "Award", "child": "a_tab"}]},
            b.column("rank_tab", ["rank_help", "ranking"]),
            b.text("rank_help", "Landed cost = price incl. GST, in rupees, with any warranty top-up and the cost "
                                "of the payment terms. Quotes that miss the RFQ score zero.", variant="caption"),
            b.data_table("ranking", [{"key": "rank", "label": "#"}, {"key": "vendor", "label": "Vendor"},
                                     {"key": "landed", "label": "Landed cost"}, {"key": "unit", "label": "Per unit"},
                                     {"key": "delivery", "label": "Delivery"}, {"key": "warranty", "label": "Warranty"},
                                     {"key": "terms", "label": "Payment"}, {"key": "score", "label": "Score"},
                                     {"key": "status", "label": "Status"}], b.path("/rows")),
            {"id": "cards", "component": "List", "children": {"path": "/cards", "componentId": "v_card"}},
            b.card("v_card", "v_body"),
            b.column("v_body", ["v_head", "v_status", "v_checks", "v_build", "v_source", "v_quote"]),
            b.text("v_head", b.path("headline")),
            b.status_badge("v_status", b.path("status")),
            b.data_table("v_checks", [{"key": "check", "label": "Check"}, {"key": "result", "label": ""},
                                      {"key": "detail", "label": "Detail"}], b.path("checks")),
            b.text("v_build", b.path("build"), variant="caption"),
            b.text("v_source", b.path("source"), variant="caption"),
            b.text("v_quote", b.fmt("Quote text: “${quote}”"), variant="caption"),
            b.column("w_tab", ["w_help", *[s["id"] for s in sliders], "w_btn"]),
            b.text("w_help", "How much each factor counts. Only quotes that meet the RFQ are scored."),
            *sliders,
            *b.labelled_button("w_btn", "Re-score", "rescore", context={"weights": b.path("/weights"), "award": b.path("/award")},
                               user_message="Re-scored with new weights"),
            b.column("a_tab", ["a_help", "a_vendor", "a_just", "a_btn"]),
            b.text("a_help", "Policy: at least three quotes that meet the RFQ, a written reason to pick anyone but "
                             "the top score, and the CFO signs above ₹40,00,000.", variant="caption"),
            b.choice("a_vendor", "Award to", "/award/vendor", vendor_opts,
                     checks=[b.required_check("/award/vendor", "Pick a vendor.")]),
            b.text_field("a_just", "Justification (needed if not the top score)", "/award/justification",
                         variant="longText"),
            *b.labelled_button("a_btn", "Prepare award for approval", "prepare_award", variant="primary",
                               context={"award": b.path("/award")},
                               checks=[b.required_check("/award/vendor", "Pick a vendor first.")],
                               user_message="Prepared the award"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        ranked = st["ranked"]
        ok = [e for e in ranked if e.compliant]
        out = [e for e in ranked if not e.compliant]
        reply = (f"{len(ok)} of {len(ranked)} quotes meet the RFQ. "
                 + (f"**{VENDORS[ok[0].vendor]['name']}** comes out on top at {inr(ok[0].landed_inr)} landed. " if ok else "")
                 + ("Out: " + "; ".join(f"{VENDORS[e.vendor]['name']} ({', '.join(n for n, s, _ in e.checks if s != 'pass')})"
                                        for e in out) + "." if out else ""))
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _rescore(self, session: Session, weights: dict, award: dict | None) -> Turn:
        st = session.state
        clean = {}
        for k in DEFAULT_WEIGHTS:
            try:
                clean[k] = min(100.0, max(0.0, float(weights.get(k, st["weights"][k]))))
            except (TypeError, ValueError):
                clean[k] = st["weights"][k]
        if not any(clean.values()):
            return Turn(reply="At least one factor needs some weight.")
        before = next((e.vendor for e in st["ranked"] if e.compliant), None)
        st["weights"] = clean
        data = self._data(st)
        if isinstance(award, dict) and (award.get("vendor") or award.get("justification")):
            data["award"] = award  # keep what the person already picked and typed
        after = next((e.vendor for e in st["ranked"] if e.compliant), None)
        change = ("The top pick is unchanged." if before == after
                  else f"The top pick moves from {VENDORS[before]['name']} to {VENDORS[after]['name']}.")
        return Turn(reply=f"Re-scored. {change}", messages=[b.update_data_model(st["compare"], data)])

    # -------------------------------------------------------------- award
    def _award(self, session: Session, award: dict) -> Turn:
        st = session.state
        chosen = award.get("vendor")
        chosen = chosen[0] if isinstance(chosen, list) and chosen else (chosen or "")
        justification = str(award.get("justification") or "")
        problems, approvers = award_rules(st["ranked"], chosen, justification)
        if problems:
            return Turn(reply="I can't prepare that award yet. " + " ".join(problems))
        e = next(x for x in st["ranked"] if x.vendor == chosen)
        q, v = st["quotes"][chosen], VENDORS[chosen]
        others = [x for x in st["ranked"] if x.vendor != chosen]
        messages = []
        for x in others:
            name = VENDORS[x.vendor]["name"]
            fixable = [n for n, s, _ in x.checks if s != "pass"] == ["Vendor documents current"]
            body = (f"Thank you for your quote for {RFQ['id']}. We've awarded this order to another vendor. "
                    + ("Your company documents on file expired, so we couldn't consider your quote this time. "
                       "Please send renewed documents so you're eligible for the next RFQ." if fixable else
                       "We'd welcome your quote on future requests."))
            messages.append({"to": name, "message": body})
        arrival = TODAY + timedelta(days=q.delivery_days)
        data = {
            "summary": [
                {"item": "Vendor", "value": v["name"]},
                {"item": "Order", "value": f"{RFQ['qty']} laptops ({RFQ['id']})"},
                {"item": "Landed cost", "value": inr(e.landed_inr)},
                {"item": "Per unit, landed", "value": inr(e.unit_inr)},
                {"item": "Payment", "value": terms(q)},
                {"item": "Expected delivery", "value": f"{arrival:%d %b %Y} (need by {RFQ['need_by']:%d %b})"},
                {"item": "Score", "value": f"{e.score:.1f} (rank {e.rank})"},
            ],
            "justification": justification.strip() or "Top score with the agreed weights; no justification needed.",
            "approvals": [{"step": str(i + 1), "approver": a, "state": "Not sent"} for i, a in enumerate(approvers)],
            "messages": messages,
            "status": "Draft",
        }
        st["award"] = {"vendor": chosen, "approvers": approvers}
        old, sid = st.get("award_sid"), session.new_surface_id("award")
        st["award_sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "summary", "just_t", "just", "appr_t", "approvals", "msg_t", "msg_help",
                              "messages", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Award draft: {RFQ['id']}"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.data_table("summary", [{"key": "item", "label": ""}, {"key": "value", "label": ""}], b.path("/summary")),
            b.text("just_t", "### Justification"),
            b.text("just", b.path("/justification")),
            b.text("appr_t", "### Approvals"),
            b.data_table("approvals", [{"key": "step", "label": "#"}, {"key": "approver", "label": "Approver"},
                                       {"key": "state", "label": "Status"}], b.path("/approvals")),
            b.text("msg_t", "### Messages to the other vendors"),
            b.text("msg_help", "Drafts only. They go out after the award is approved, not before.", variant="caption"),
            b.data_table("messages", [{"key": "to", "label": "To"}, {"key": "message", "label": "Draft"}],
                         b.path("/messages")),
            b.row("actions", ["submit"], justify="end"),
            *b.labelled_button("submit", "Submit for approval (demo)", "submit_award", variant="primary",
                               user_message="Submitted the award for approval"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)]
        st["award_data"] = data
        return Turn(reply=f"Award draft ready for **{v['name']}** at {inr(e.landed_inr)}. It needs "
                          f"{' and '.join(approvers)}. Nothing goes to any vendor until it's approved.", messages=msgs)

    def _submit(self, session: Session) -> Turn:
        st = session.state
        data = st["award_data"]
        if data["status"] != "Draft":
            return Turn(reply="It's already been submitted.")
        data["status"] = "Waiting for approval"
        data["approvals"][0]["state"] = "Waiting (demo)"
        return Turn(reply=f"Submitted to {data['approvals'][0]['approver']} (demo: no one was notified).",
                    messages=[b.update_data_model(st["award_sid"], data)])
