"""Deal desk: a rep describes the customer's ask; the agent builds a quote that
stays inside pricing policy and shows structures that get the customer what
they want with less discount.

    "Northwind wants 6 sites, 180 users, analytics, 1 year, 25% off"
        ─► quote surface: configuration, line items, ACV, TCV, margin,
           who has to approve, and up to three alternative structures
    Recalculate / Use this option ─► updateDataModel in place
    Submit for approval ─► justification needed above the rep's authority;
                           an approval card with the full chain
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import Ask, llm_ask, rule_ask
from pricing import APPROVAL_TIERS, MARGIN_FLOOR, PRICE_BOOK, Config, inr, options_for_target, price

ADDONS = [("analytics", "Analytics"), ("api", "API and integrations"), ("premium_support", "Premium support")]
CHAIN = [name for _, name in APPROVAL_TIERS]


class DealDeskAgent:
    title = "Deal desk agent (A2UI)"
    greeting = (
        "Tell me what the customer wants, the way you'd tell your manager. For example: *\"Northwind Foods wants "
        "6 sites, 180 users, analytics and premium support, 1 year, and 25% off. They have a quote from Stackly.\"*"
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            return self._on_action(session, action["action"])
        notes: list[str] = []
        if llm.is_mock:
            ask = rule_ask(message or "")
        else:
            try:
                ask = llm_ask(llm, message or "")
                if ask.dropped:
                    notes.append("Dropped because the message doesn't contain the model's value: "
                                 + ", ".join(ask.dropped))
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                ask = rule_ask(message or "")
        if not ask.users and not ask.sites:
            return Turn(reply="How many sites and users does the customer need?", notes=notes)
        turn = self._quote(session, ask, notes)
        if ask.review:  # fail safe: say what wasn't read, so the rep fixes it before anything is priced for approval
            turn.reply = (f"✋ I couldn't read {ask.review_why} from your message, so check those on the Configure "
                          "tab before you submit. " + turn.reply)
        return turn

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") not in st["live"]:
            return Turn(reply="That quote is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        if name == "recalculate":
            return self._recalc(session, ctx.get("cfg") or {})
        if name == "use_option":
            return self._use_option(session, ctx.get("option"))
        if name == "submit":
            return self._submit(session, ctx.get("cfg") or {}, str(ctx.get("justification") or ""))
        return Turn(reply=f"I don't know how to handle '{name}'.")

    # ------------------------------------------------------------ quote
    def _cfg_from_ui(self, ui: dict) -> tuple[Config | None, str]:
        def first(v):
            return (v[0] if v else "") if isinstance(v, list) else (v or "")
        try:
            sites, users = int(float(ui.get("sites") or 0)), int(float(ui.get("users") or 0))
            disc = float(ui.get("discount") or 0) / 100
            svc = float(ui.get("services_discount") or 0) / 100
        except (TypeError, ValueError):
            return None, "Sites, users and discounts must be numbers."
        if not (1 <= sites <= 200 and 1 <= users <= 20000):
            return None, "Sites must be 1 to 200 and users 1 to 20,000."
        if not (0 <= disc <= 0.5):
            return None, "The extra discount must be between 0 and 50%."
        term = first(ui.get("term"))
        addons = [a for a in (ui.get("addons") or []) if a in dict(ADDONS)]
        return Config(sites, users, addons, int(term) if str(term).isdigit() else 1,
                      first(ui.get("payment")) or "annual", disc, svc), ""

    def _ui_from_cfg(self, c: Config) -> dict:
        return {"sites": str(c.sites), "users": str(c.users), "addons": list(c.addons), "term": [str(c.term_years)],
                "payment": [c.payment], "discount": round(c.discount * 100), "services_discount": round(c.services_discount * 100)}

    def _data(self, st: dict) -> dict:
        c = st["cfg"]
        deal = price(Config(c.sites, c.users, list(c.addons), c.term_years, c.payment, c.discount, c.services_discount))
        st["deal"] = deal
        ask = st["ask"]
        opts = options_for_target(c, ask.asked_discount) if ask.asked_discount else []
        st["options"] = [o[0] for o in opts]
        gap = (ask.asked_discount - deal.effective_discount) if ask.asked_discount else 0
        return {
            "cfg": self._ui_from_cfg(c),
            "kpi": {"acv": inr(deal.acv), "tcv": inr(deal.tcv), "off": f"{deal.effective_discount:.1%}",
                    "margin": f"{deal.margin:.1%}", "approver": deal.approver},
            "lines": [{"item": l.item, "qty": f"{l.qty:g}", "list": inr(l.list_total), "net": inr(l.net_total),
                       "note": l.note or "–"} for l in deal.lines],
            "notes": " ".join(deal.problems + deal.notes) or "No policy notes.",
            "ask": (f"{ask.customer or 'The customer'} asked for {ask.asked_discount:.0%} off list. "
                    + ("This quote meets it." if gap <= 0.0005 else f"This quote is {gap:.1%} short of it.")
                    if ask.asked_discount else "No discount asked for."),
            "options": [{"headline": f"**{o.term_years}-year, {o.payment} payment, {round(o.discount * 100)}% extra**",
                         "detail": f"ACV {inr(d.acv)} · {d.effective_discount:.1%} off list · margin {d.margin:.1%}",
                         "approver": f"Approver: {d.approver}", "index": i}
                        for i, (o, d) in enumerate(opts)],
            "justification": "",
            "competitor": ask.competitor,
        }

    def _quote(self, session: Session, ask: Ask, notes: list[str]) -> Turn:
        st = session.state
        st["ask"] = ask
        st["cfg"] = Config(ask.sites or 1, ask.users or 50, list(ask.addons), ask.term_years or 1,
                           ask.payment or "annual", 0.0)
        if ask.asked_discount:
            # The customer asks for a price off list; volume and term discounts already count toward it,
            # so start from the smallest extra discount that gets there.
            for d in range(0, 51):
                st["cfg"].discount = d / 100
                if price(st["cfg"]).effective_discount + 1e-9 >= ask.asked_discount:
                    break
        old, sid = st.get("quote"), session.new_surface_id("quote")
        st["quote"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "ask", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Quote: {ask.customer or 'new customer'}"),
            b.status_badge("badge", b.fmt("Approver: ${/kpi/approver}"), tone="attention"),
            b.row("kpis", ["k_acv", "k_tcv", "k_off", "k_margin"]),
            b.kpi_tile("k_acv", "Annual value", b.path("/kpi/acv")),
            b.kpi_tile("k_tcv", "Total contract value", b.path("/kpi/tcv")),
            b.kpi_tile("k_off", "Off list (subscription)", b.path("/kpi/off")),
            b.kpi_tile("k_margin", f"Gross margin (floor {MARGIN_FLOOR:.0%})", b.path("/kpi/margin")),
            b.text("ask", b.path("/ask")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Configure", "child": "cfg_tab"}, {"title": "Line items", "child": "lines_tab"},
                {"title": "Options", "child": "opt_tab"}, {"title": "Submit", "child": "sub_tab"}]},
            b.column("cfg_tab", ["c_row", "c_addons", "c_term", "c_pay", "c_disc", "c_svc", "c_btn"]),
            b.row("c_row", ["c_sites", "c_users"]),
            b.text_field("c_sites", "Sites", "/cfg/sites", variant="number",
                         checks=[b.numeric_check("/cfg/sites", "1 to 200 sites.", min=1, max=200)]),
            b.text_field("c_users", "Users", "/cfg/users", variant="number",
                         checks=[b.numeric_check("/cfg/users", "1 to 20,000 users.", min=1, max=20000)]),
            b.choice("c_addons", "Add-ons", "/cfg/addons", ADDONS, multiple=True, chips=True),
            b.choice("c_term", "Term", "/cfg/term", [("1", "1 year"), ("2", "2 years (4% off)"),
                                                    ("3", "3 years (8% off)")], chips=True),
            b.choice("c_pay", "Payment", "/cfg/payment", [("annual", "Annual upfront"), ("quarterly", "Quarterly (+3%)")],
                     chips=True),
            {"id": "c_disc", "component": "Slider", "label": "Extra discount on subscription (%)",
             "value": b.path("/cfg/discount"), "min": 0, "max": 50, "steps": 50},
            {"id": "c_svc", "component": "Slider", "label": "Discount on implementation (%, max 10)",
             "value": b.path("/cfg/services_discount"), "min": 0, "max": 20, "steps": 20},
            *b.labelled_button("c_btn", "Recalculate", "recalculate", variant="primary",
                               context={"cfg": b.path("/cfg")}, user_message="Recalculated the quote"),
            b.column("lines_tab", ["lines", "notes"]),
            b.data_table("lines", [{"key": "item", "label": "Item"}, {"key": "qty", "label": "Qty"},
                                   {"key": "list", "label": "List / year"}, {"key": "net", "label": "Net / year"},
                                   {"key": "note", "label": "Note"}], b.path("/lines")),
            b.text("notes", b.path("/notes"), variant="caption"),
            b.column("opt_tab", ["o_help", "o_list"]),
            b.text("o_help", "Structures that reach the customer's ask with the least approval: same products, "
                             "different term, payment and extra discount.", variant="caption"),
            {"id": "o_list", "component": "List", "children": {"path": "/options", "componentId": "o_card"}},
            b.card("o_card", "o_body"),
            b.column("o_body", ["o_head", "o_detail", "o_appr", "o_btn"]),
            b.text("o_head", b.path("headline")),
            b.text("o_detail", b.path("detail"), variant="caption"),
            b.text("o_appr", b.path("approver"), variant="caption"),
            *b.labelled_button("o_btn", "Use this", "use_option", context={"option": b.path("index")},
                               user_message="Switched to this structure"),
            b.column("sub_tab", ["s_help", "s_comp", "s_just", "s_btn"]),
            b.text("s_help", "Anything above your 10% authority goes to the deal desk with a reason. Margin below "
                             f"{MARGIN_FLOOR:.0%} always needs the CFO.", variant="caption"),
            b.text_field("s_comp", "Competitor (if any)", "/competitor"),
            b.text_field("s_just", "Why this discount (needed above 10%)", "/justification", variant="longText"),
            *b.labelled_button("s_btn", "Submit for approval", "submit", variant="primary",
                               context={"cfg": b.path("/cfg"), "justification": b.path("/justification")},
                               user_message="Submitted the quote for approval"),
        ]
        data = self._data(st)
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)]
        deal = st["deal"]
        who = ("is within your own authority" if deal.approver == CHAIN[0]
               else f"needs **{deal.approver}** to approve")
        reply = (f"As asked, the quote comes to **{inr(deal.acv)} a year** ({deal.effective_discount:.1%} off list, "
                 f"{deal.margin:.1%} margin) and {who}.")
        if st["options"]:
            best = price(st["options"][0])
            if CHAIN.index(best.approver) < CHAIN.index(deal.approver):
                o = st["options"][0]
                reply += (f" A {o.term_years}-year {o.payment} deal gives them the same {ask.asked_discount:.0%} off "
                          f"and only needs {best.approver}. See Options.")
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _recalc(self, session: Session, ui: dict) -> Turn:
        st = session.state
        cfg, err = self._cfg_from_ui(ui)
        if err:
            return Turn(reply=err)
        st["cfg"] = cfg
        data = self._data(st)
        deal = st["deal"]
        problems = " ".join(deal.problems)
        return Turn(reply=(problems + " " if problems else "")
                    + f"Now {inr(deal.acv)} a year, {deal.margin:.1%} margin, approver {deal.approver}.",
                    messages=[b.update_data_model(st["quote"], data)])

    def _use_option(self, session: Session, index) -> Turn:
        st = session.state
        try:
            cfg = st["options"][int(index)]
        except (TypeError, ValueError, IndexError):
            return Turn(reply="That option is no longer available.")
        st["cfg"] = Config(cfg.sites, cfg.users, list(cfg.addons), cfg.term_years, cfg.payment, cfg.discount,
                           cfg.services_discount)
        data = self._data(st)
        deal = st["deal"]
        return Turn(reply=f"Switched to {cfg.term_years} years, {cfg.payment}, {round(cfg.discount * 100)}% extra: "
                          f"{inr(deal.acv)} a year, approver {deal.approver}.",
                    messages=[b.update_data_model(st["quote"], data)])

    def _submit(self, session: Session, ui: dict, justification: str) -> Turn:
        st = session.state
        cfg, err = self._cfg_from_ui(ui)
        if err:
            return Turn(reply=err)
        deal = price(cfg)
        if deal.problems:
            return Turn(reply="Fix these first: " + " ".join(deal.problems))
        level = CHAIN.index(deal.approver)
        if level > 0 and len(justification.strip()) < 30:
            return Turn(reply=f"This needs {deal.approver}. Add a reason of at least 30 characters, such as the "
                              "competing offer or the strategic value.")
        chain = CHAIN[1:level + 1] if level else []
        ask = st["ask"]
        sid = session.new_surface_id("approval")
        st["live"].add(sid)
        data = {
            "summary": [
                {"k": "Customer", "v": ask.customer or "–"},
                {"k": "Configuration", "v": f"{cfg.sites} sites, {cfg.users} users"
                                            + (", " + ", ".join(dict(ADDONS)[a] for a in cfg.addons) if cfg.addons else "")},
                {"k": "Term and payment", "v": f"{cfg.term_years} year(s), {cfg.payment}"},
                {"k": "Annual value", "v": inr(deal.acv)},
                {"k": "Total contract value", "v": inr(deal.tcv)},
                {"k": "Off list", "v": f"{deal.effective_discount:.1%} (extra {cfg.discount:.0%} from you)"},
                {"k": "Gross margin", "v": f"{deal.margin:.1%}"},
            ],
            "chain": [{"step": str(i + 1), "approver": a, "state": "Waiting (demo)" if i == 0 else "Not yet"}
                      for i, a in enumerate(chain)] or [{"step": "–", "approver": "Within your authority",
                                                         "state": "No approval needed"}],
            "why": justification.strip() or "Within the rep's authority.",
        }
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "summary", "why_t", "why", "chain_t", "chain", "foot"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Approval request: {ask.customer or 'quote'}"),
            b.status_badge("badge", "Submitted (demo)" if chain else "Ready to send", tone="attention"),
            b.data_table("summary", [{"key": "k", "label": ""}, {"key": "v", "label": ""}], b.path("/summary")),
            b.text("why_t", "### Reason"),
            b.text("why", b.path("/why")),
            b.text("chain_t", "### Approvals"),
            b.data_table("chain", [{"key": "step", "label": "#"}, {"key": "approver", "label": "Approver"},
                                   {"key": "state", "label": "Status"}], b.path("/chain")),
            b.text("foot", "Demo: nobody was notified and no quote went to the customer.", variant="caption"),
        ]
        return Turn(reply=(f"Sent to {chain[0]} first" + (f", then {', '.join(chain[1:])}" if len(chain) > 1 else "")
                           + " (demo)." if chain else "This is within your authority, so it can go to the customer "
                                                      "as is (demo: nothing was sent)."),
                    messages=[b.create_surface(sid, comps, data)])
