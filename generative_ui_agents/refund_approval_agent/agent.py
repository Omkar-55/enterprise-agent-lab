"""Refund approval agent: human-in-the-loop refunds as generated UI.

    queue (A2UI List with a template per ticket)
      └─ Review ─► approval card: order, policy checks, recommendation,
                    editable decision and customer reply
                      ├─ Approve  ─► receipt with audit trail
                      ├─ Escalate ─► receipt: sent to finance
                      └─ Reject   ─► receipt
                    Back to queue ◄─┘

The agent prepares; a person decides. Approve is disabled in the browser when
the amount is above the approver's limit (A2UI `@checks`), and the server
re-checks everything it receives, including the override-needs-a-note rule.
"""

from __future__ import annotations

import copy
from datetime import datetime

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from policy import APPROVER_LIMIT, ISSUES, RESOLUTIONS, Assessment, evaluate, validate_decision
from store import INBOX, ORDERS, Order, Ticket, find_ticket
from triage import Triage, llm_triage, rule_triage

RESULT_LABEL = {"pass": "✅ Pass", "warn": "⚠️ Review", "fail": "❌ Fail"}
TONE = {"full_refund": "positive", "partial_refund": "positive", "replacement": "neutral", "reject": "negative"}


def inr(v: float) -> str:
    return f"₹{v:,.0f}"


class RefundApprovalAgent:
    title = "Refund approval agent (A2UI)"
    greeting = (
        "I prepare refund decisions for the support team; you approve them. Say *\"show the queue\"* to see open "
        "tickets, or paste a customer message that mentions an order id (try OD-58277)."
    )

    # ------------------------------------------------------------------ entry
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("inbox", copy.deepcopy(INBOX))
        st.setdefault("audit", [])
        st.setdefault("triage", {})
        if action:
            return self._on_action(session, llm, action["action"])
        return self._on_message(session, llm, message or "")

    def _on_message(self, session: Session, llm: LLM, text: str) -> Turn:
        st = session.state
        tri, notes = self._triage(llm, text)
        if tri.order_id:
            if tri.order_id not in ORDERS:
                return Turn(reply=f"I can't find order {tri.order_id}. Check the id, or say \"show the queue\".")
            n = sum(1 for t in st["inbox"] if t.ticket_id.startswith("TCK-NEW")) + 1
            ticket = Ticket(f"TCK-NEW{n}", tri.order_id, "Pasted", datetime.now().strftime("%Y-%m-%d %H:%M"), text)
            st["inbox"].insert(0, ticket)
            st["triage"][ticket.ticket_id] = tri
            return self._open_ticket(session, ticket, notes)
        return self._queue(session, "Here are the open refund tickets.")

    # ---------------------------------------------------------------- actions
    def _on_action(self, session: Session, llm: LLM, act: dict) -> Turn:
        st = session.state
        name, ctx = act.get("name"), act.get("context") or {}
        if act.get("surfaceId") != st.get("surface"):
            return Turn(reply="That card is out of date. Please use the latest one below.")
        if name == "show_queue":
            return self._queue(session, "Back to the queue.")
        if name == "review_ticket":
            ticket = find_ticket(str(ctx.get("ticket_id", "")), st["inbox"])
            if not ticket or ticket.status != "open":
                return Turn(reply="That ticket is no longer open.")
            notes: list[str] = []
            if ticket.ticket_id not in st["triage"]:
                st["triage"][ticket.ticket_id], notes = self._triage(llm, ticket.message)
            return self._open_ticket(session, ticket, notes)
        if name in {"approve", "reject", "escalate"}:
            return self._decide(session, name, ctx.get("decision") or {})
        return Turn(reply=f"I don't know how to handle '{name}'.")

    def _triage(self, llm: LLM, text: str) -> tuple[Triage, list[str]]:
        if llm.is_mock:
            return rule_triage(text), []
        try:
            return llm_triage(llm, text), []
        except LLMError as exc:
            return rule_triage(text), [f"LLM triage failed, used rules instead: {exc}"]

    def _assess(self, order: Order, tri: Triage) -> Assessment:
        affected = None
        if tri.issue == "damaged" and tri.affected_pieces:
            per_piece = max((i.piece_price for i in order.items), default=0)
            affected = round(per_piece * tri.affected_pieces)
        return evaluate(order, tri.issue, affected)

    # ------------------------------------------------------------- decisions
    def _decide(self, session: Session, verb: str, decision: dict) -> Turn:
        st = session.state
        ticket = find_ticket(st.get("ticket_id", ""), st["inbox"])
        if not ticket or ticket.status != "open":
            return Turn(reply="That ticket is no longer open.")
        order = ORDERS[ticket.order_id]
        tri: Triage = st["triage"][ticket.ticket_id]
        rec = self._assess(order, tri)
        resolution = (decision.get("resolution") or [""])[0] if isinstance(decision.get("resolution"), list) \
            else str(decision.get("resolution") or "")
        if verb == "reject":
            resolution = "reject"
        try:
            amount = float(decision.get("amount") or 0)
        except (TypeError, ValueError):
            amount = -1.0
        if resolution in {"replacement", "reject"}:
            amount = 0.0
        note = str(decision.get("note") or "")

        if verb == "escalate":
            problems = [] if resolution in RESOLUTIONS else ["Pick a resolution to propose to finance."]
        else:
            problems = validate_decision(order, resolution, amount, note, rec)
        if problems:
            # Nothing changes on screen; the card stays editable.
            return Turn(reply="I couldn't record that yet. " + " ".join(problems))

        reply_text = str(decision.get("reply") or "")
        if reply_text.strip() == st.get("draft_reply", "").strip():
            # Approver didn't edit the draft: rewrite it for the final decision.
            reply_text = self._draft_reply(order, tri, resolution, amount, escalated=verb == "escalate")
        overridden = resolution != rec.resolution or abs(amount - rec.amount) > 0.5
        entry = {
            "ticket": ticket.ticket_id, "order": order.order_id, "action": verb,
            "resolution": RESOLUTIONS[resolution], "amount": amount,
            "recommended": f"{RESOLUTIONS[rec.resolution]} {inr(rec.amount) if rec.amount else ''}".strip(),
            "override": overridden, "note": note.strip(), "at": datetime.now().strftime("%d %b %Y, %H:%M"),
        }
        st["audit"].append(entry)
        ticket.status = {"approve": "resolved", "reject": "rejected", "escalate": "escalated"}[verb]
        ticket.resolution = entry

        old = st.get("surface")
        sid = session.new_surface_id("refund")
        st["surface"] = sid
        msgs = ([b.delete_surface(old)] if old else []) + self._receipt(sid, ticket, order, entry, reply_text)
        headline = {
            "approve": f"Recorded: {RESOLUTIONS[resolution].lower()}"
                       + (f" of {inr(amount)}" if amount else "") + f" for {order.order_id}.",
            "reject": f"Recorded: refund rejected for {order.order_id}.",
            "escalate": f"Escalated {order.order_id} to finance for approval.",
        }[verb]
        return Turn(reply=headline + " Demo only: no money moved and no message was sent.", messages=msgs)

    # -------------------------------------------------------------- surfaces
    def _queue(self, session: Session, reply: str) -> Turn:
        st = session.state
        open_tickets = [t for t in st["inbox"] if t.status == "open"]
        done = [t for t in st["inbox"] if t.status != "open"]
        rows = []
        for t in open_tickets:
            o = ORDERS.get(t.order_id)
            tri = st["triage"].get(t.ticket_id) or rule_triage(t.message)
            rows.append({
                "ticket_id": t.ticket_id,
                "headline": f"**{t.ticket_id}** · {o.customer if o else '?'} · {t.order_id} · {inr(o.total) if o else ''}",
                "preview": (t.message[:140] + "…") if len(t.message) > 140 else t.message,
                "issue": ("✋ Check the reading: " if tri.review else "") + ISSUES[tri.issue],
                "meta": f"{t.channel}, {t.received}",
            })
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "stats", "list", "empty"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Refund queue"),
            b.status_badge("badge", f"{len(open_tickets)} open", tone="attention" if open_tickets else "positive"),
            b.row("stats", ["k_open", "k_done", "k_limit"]),
            b.kpi_tile("k_open", "Open tickets", str(len(open_tickets))),
            b.kpi_tile("k_done", "Decided this session", str(len(done))),
            b.kpi_tile("k_limit", "Your approval limit", inr(APPROVER_LIMIT)),
            # One template, rendered once per ticket in /tickets. Paths inside are relative to the item.
            {"id": "list", "component": "List", "children": {"path": "/tickets", "componentId": "item"}},
            b.card("item", "item_row"),
            b.row("item_row", ["item_text", "item_side"], align="center"),
            b.column("item_text", ["item_head", "item_preview", "item_meta"]),
            b.text("item_head", b.path("headline")),
            b.text("item_preview", b.path("preview")),
            b.text("item_meta", b.path("meta"), variant="caption"),
            b.column("item_side", ["item_issue", "item_btn"], align="end"),
            b.status_badge("item_issue", b.path("issue"), tone="attention"),
            *b.labelled_button("item_btn", "Review", "review_ticket", variant="primary",
                               context={"ticket_id": b.path("ticket_id")}, user_message="Opened a ticket"),
            b.text("empty", "Queue is clear." if not open_tickets else "", variant="caption"),
        ]
        old = st.get("surface")
        sid = session.new_surface_id("queue")
        st["surface"] = sid
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, {"tickets": rows})]
        return Turn(reply=reply, messages=msgs)

    def _open_ticket(self, session: Session, ticket: Ticket, notes: list[str]) -> Turn:
        st = session.state
        order = ORDERS[ticket.order_id]
        tri: Triage = st["triage"][ticket.ticket_id]
        rec = self._assess(order, tri)
        draft = self._draft_reply(order, tri, rec.resolution, rec.amount, escalated=rec.needs_finance)
        st["ticket_id"], st["draft_reply"] = ticket.ticket_id, draft
        old = st.get("surface")
        sid = session.new_surface_id("refund")
        st["surface"] = sid
        msgs = ([b.delete_surface(old)] if old else []) + self._approval_card(sid, ticket, order, tri, rec, draft)
        verdict = RESOLUTIONS[rec.resolution] + (f" of {inr(rec.amount)}" if rec.amount else "")
        reply = f"I recommend **{verdict.lower()}** for {order.order_id}. {rec.rationale} You decide."
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _approval_card(self, sid: str, ticket: Ticket, order: Order, tri: Triage, rec: Assessment,
                       draft: str) -> list[dict]:
        verdict = RESOLUTIONS[rec.resolution] + (f" · {inr(rec.amount)}" if rec.amount else "")
        amount_checks = [
            b.numeric_check("/decision/amount", f"Enter an amount from ₹0 to {inr(order.total)}.", min=0, max=order.total),
        ]
        approve_checks = [
            b.required_check("/decision/resolution", "Pick a resolution."),
            b.numeric_check("/decision/amount",
                            f"Above your {inr(APPROVER_LIMIT)} limit. Use Escalate to finance.", max=APPROVER_LIMIT),
        ]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "meta", "quote", "tabs", "rec", "risk", "div", "decision_title",
                              "d_row", "d_note", "d_reply", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {ticket.ticket_id}: {ISSUES[tri.issue]}"),
            b.status_badge("badge", f"Recommended: {verdict}", tone=TONE[rec.resolution]),
            b.text("meta", f"{ticket.channel}, {ticket.received} · **{order.customer}** ({order.customer_tier}) · "
                           f"Order **{order.order_id}** on {order.ordered_on:%d %b} · {order.payment} · "
                           f"Total {inr(order.total)}", variant="caption"),
            b.text("quote", f"“{ticket.message}”"),
            {"id": "tabs", "component": "Tabs",
             "tabs": [{"title": "Policy checks", "child": "checks"}, {"title": "Order items", "child": "items"}]},
            b.data_table("checks", [{"key": "check", "label": "Check"}, {"key": "result", "label": "Result"},
                                    {"key": "detail", "label": "Detail"}], b.path("/checks")),
            b.data_table("items", [{"key": "name", "label": "Item"}, {"key": "qty", "label": "Qty", "format": "number"},
                                   {"key": "price", "label": "Price", "format": "currency"}], b.path("/items")),
            b.text("rec", f"**Recommendation:** {verdict}. {rec.rationale}"),
            b.text("risk", " ".join(x for x in [
                f"✋ I wasn't sure how to read this message ({tri.review_why}). Check the issue and amount yourself "
                "before deciding." if tri.review else "",
                "⚠️ Refund history needs a look before you approve." if rec.risk_flag else ""] if x),
                   variant="caption"),
            b.divider("div"),
            b.text("decision_title", "### Your decision"),
            b.row("d_row", ["d_resolution", "d_amount"]),
            b.choice("d_resolution", "Resolution", "/decision/resolution", list(RESOLUTIONS.items()),
                     checks=[b.required_check("/decision/resolution", "Pick a resolution.")]),
            b.text_field("d_amount", "Refund amount (₹)", "/decision/amount", variant="number", checks=amount_checks),
            b.text_field("d_note", "Internal note (needed if you change the recommendation)", "/decision/note",
                         variant="longText", placeholder="Why you decided this"),
            b.text_field("d_reply", "Reply to customer (draft, edit as needed)", "/decision/reply", variant="longText"),
            b.row("actions", ["reject", "escalate", "approve"], justify="end"),
            *b.labelled_button("reject", "Reject", "reject", variant="borderless",
                               context={"decision": b.path("/decision")}, user_message="Rejected the refund"),
            *b.labelled_button("escalate", "Escalate to finance", "escalate",
                               context={"decision": b.path("/decision")}, user_message="Escalated to finance"),
            *b.labelled_button("approve", "Approve", "approve", variant="primary", checks=approve_checks,
                               context={"decision": b.path("/decision")}, user_message="Approved the decision"),
        ]
        data = {
            "checks": [{"check": c.name, "result": RESULT_LABEL[c.result], "detail": c.detail} for c in rec.checks],
            "items": [{"name": i.name, "qty": i.qty, "price": i.price} for i in order.items]
                     + ([{"name": "Shipping", "qty": 1, "price": order.shipping_fee}] if order.shipping_fee else []),
            "decision": {"resolution": [rec.resolution], "amount": rec.amount, "note": "", "reply": draft},
        }
        return [b.create_surface(sid, comps, data)]

    def _receipt(self, sid: str, ticket: Ticket, order: Order, entry: dict, reply_text: str) -> list[dict]:
        verb = entry["action"]
        title = {"approve": "Decision recorded", "reject": "Refund rejected", "escalate": "Sent to finance"}[verb]
        tone = {"approve": "positive", "reject": "negative", "escalate": "attention"}[verb]
        rows = [
            {"field": "Ticket", "value": f"{ticket.ticket_id} · {order.order_id} · {order.customer}"},
            {"field": "Decision", "value": entry["resolution"] + (f" · {inr(entry['amount'])}" if entry["amount"] else "")},
            {"field": "Agent recommended", "value": entry["recommended"]},
            {"field": "Changed recommendation", "value": "Yes" if entry["override"] else "No"},
            {"field": "Internal note", "value": entry["note"] or "–"},
            {"field": "Decided by", "value": "Support lead (you)" if verb != "escalate" else "Pending: finance"},
            {"field": "Time", "value": entry["at"]},
        ]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "audit", "reply_title", "reply", "caveat", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {title}"),
            b.status_badge("badge", entry["resolution"], tone=tone),
            b.data_table("audit", [{"key": "field", "label": "Audit trail"}, {"key": "value", "label": ""}],
                         b.path("/audit")),
            b.text("reply_title", "### Reply to customer"),
            b.text("reply", b.path("/reply")),
            b.text("caveat", "Demo: refunds aren't processed and replies aren't sent. In production this step calls "
                             "the payments and helpdesk APIs.", variant="caption"),
            b.row("actions", ["back"], justify="end"),
            *b.labelled_button("back", "Back to queue", "show_queue", variant="primary"),
        ]
        return [b.create_surface(sid, comps, {"audit": rows, "reply": reply_text})]

    # ---------------------------------------------------------- reply draft
    def _draft_reply(self, order: Order, tri: Triage, resolution: str, amount: float, escalated: bool) -> str:
        first = order.customer.split()[0]
        body = {
            "full_refund": f"We've approved a full refund of {inr(amount)} to your {order.payment}. "
                           "You'll see it in 5 to 7 working days.",
            "partial_refund": f"We've approved a refund of {inr(amount)} for the affected items, back to your "
                              f"{order.payment}, within 5 to 7 working days. You can keep the rest of the order.",
            "replacement": "We'll send a replacement at no cost and arrange pickup of the item you received. "
                           "You'll get tracking details within 48 hours.",
            "reject": "We're unable to offer a refund on this order under our return policy. If something else is "
                      "wrong with it, reply here and we'll take another look.",
        }[resolution]
        if escalated and resolution in {"full_refund", "partial_refund"}:
            body = (f"Because of the amount involved, our finance team is reviewing a refund of {inr(amount)}. "
                    "We'll confirm within 2 working days.")
        return f"Hi {first},\n\n{tri.empathy} {body}\n\nRegards,\nCustomer Care"
