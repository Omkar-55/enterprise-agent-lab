"""Loan offer agent: a configurable offer as generated UI, with live quotes.

    message ─► (missing income?) ─► "about you" form
           └─► offer surface: products table, sliders, live EMI and key facts
                   live values are A2UI 1.0 agent functions: the renderer sends
                   callAgentFunction(quoteEmi / quoteSummary / checkAffordability)
                   and the agent answers with agentFunctionResponse
               ─► Review ─► Key Fact Statement + customer's own consent boxes
                              ─► Submit ─► application received (demo)

The bank's maths lives in `lending.py`. The model only extracts the
customer's stated numbers.
"""

from __future__ import annotations

import random
from dataclasses import asdict

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import FunctionError, Session, Turn

from intake import llm_profile, rule_profile
from lending import (COOLING_OFF_DAYS, FOIR_LIMIT, MIN_AMOUNT, PRODUCTS, Profile, available, best_amount, inr,
                     quote)

LENDING = "https://github.com/enterprise-agent-lab/catalogs/lending/v1/catalog.json"
LOAN_ARGS = {"product": b.path("/loan/product/0"), "amount": b.path("/loan/amount"),
             "tenureMonths": b.path("/loan/tenure")}


def agent_fn(name: str) -> dict:
    return {"@call": name, "catalogId": LENDING, "args": LOAN_ARGS}


class LoanOfferAgent:
    title = "Loan offer agent (A2UI)"
    greeting = (
        "I can show you personal loan options from Demo Bank that fit your income. Tell me how much you need and "
        "what you earn, for example *\"I need 5 lakh for my sister's wedding. I earn 1.2L a month and pay a 15k EMI "
        "on my car.\"*"
    )

    # ------------------------------------------------------------------ entry
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        if action:
            return self._on_action(session, action["action"])
        notes: list[str] = []
        if llm.is_mock:
            prof = rule_profile(message or "")
        else:
            try:
                prof = llm_profile(llm, message or "")
            except LLMError as exc:
                notes.append(f"LLM intake failed, used rules instead: {exc}")
                prof = rule_profile(message or "")
        old: Profile | None = session.state.get("profile")
        if old:  # follow-up message: keep what we already know
            for k, v in asdict(prof).items():
                if v and v != Profile().__dict__.get(k):
                    setattr(old, k, v)
            prof = old
        session.state["profile"] = prof
        if not prof.monthly_income:
            return self._ask_profile(session, prof, notes)
        return self._offers(session, prof, notes)

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") != st.get("surface"):
            return Turn(reply="That card is out of date. Please use the latest one below.")
        ctx, name = act.get("context") or {}, act.get("name")
        prof: Profile = st.get("profile") or Profile()
        if name == "set_profile":
            about = ctx.get("about") or {}
            try:
                prof.monthly_income = float(about.get("income") or 0)
                prof.existing_emi = float(about.get("emi") or 0)
            except (TypeError, ValueError):
                return Turn(reply="Please enter numbers in rupees.")
            prof.salary_account = bool(about.get("salary_account"))
            prof.home_loan = bool(about.get("home_loan"))
            if prof.monthly_income <= 0:
                return Turn(reply="I need your monthly take-home income to work out what fits.")
            st["profile"] = prof
            return self._offers(session, prof, [])
        if name == "review":
            loan = ctx.get("loan") or {}
            try:
                q = quote(_first(loan.get("product")), float(loan.get("amount") or 0), int(loan.get("tenure") or 0), prof)
            except (ValueError, TypeError) as exc:
                return Turn(reply=f"I couldn't read that offer: {exc}")
            if not q.affordable:  # the server re-checks what the browser allowed
                return Turn(reply=q.problem)
            st["quote"] = q
            return self._kfs(session, q)
        if name == "change":
            return self._offers(session, prof, [], keep=st.get("quote"))
        if name == "submit":
            q = st.get("quote")
            if not q:
                return Turn(reply="Start from an offer first.")
            consent = ctx.get("consent") or {}
            if not (consent.get("kfs") and consent.get("bureau")):
                return Turn(reply="Both confirmations are needed before I can submit.")
            ref = f"DBL-{random.randint(100000, 999999)}"
            st["submitted"] = ref
            return self._received(session, q, ref)
        return Turn(reply=f"I don't know how to handle '{name}'.")

    # ------------------------------------------------------ agent functions
    def call_function(self, session: Session, name: str, catalog_id: str, args: dict):
        if catalog_id != LENDING:
            raise FunctionError("UNKNOWN_FUNCTION", f"No functions in catalog {catalog_id}")
        prof: Profile | None = session.state.get("profile")
        if prof is None:
            raise FunctionError("INVALID_FUNCTION_CALL", "No applicant profile in this session.")
        try:
            q = quote(str(args.get("product") or ""), float(args.get("amount") or 0),
                      int(float(args.get("tenureMonths") or 0)), prof)
        except (ValueError, TypeError) as exc:
            raise FunctionError("INVALID_FUNCTION_CALL", str(exc)) from exc
        if name == "quoteEmi":
            return f"{inr(q.emi)} / month"
        if name == "quoteSummary":
            return (f"{q.product.annual_rate:.2f}% p.a. · APR {q.apr:.2f}% · fee {inr(q.fee)} · "
                    f"interest {inr(q.total_interest)} · you repay {inr(q.total_payable)} over {q.tenure} months")
        if name == "checkAffordability":
            return {"valid": q.affordable, "message": q.problem} if not q.affordable else {"valid": True}
        raise FunctionError("UNKNOWN_FUNCTION", f"Unknown function {name}")

    # -------------------------------------------------------------- surfaces
    def _swap(self, session: Session, prefix: str, msgs_for) -> list[dict]:
        old = session.state.get("surface")
        sid = session.new_surface_id(prefix)
        session.state["surface"] = sid
        return ([b.delete_surface(old)] if old else []) + msgs_for(sid)

    def _ask_profile(self, session: Session, prof: Profile, notes: list[str]) -> Turn:
        def build(sid: str) -> list[dict]:
            comps = [
                b.card("root", "body"),
                b.column("body", ["title", "why", "row", "salary", "home", "actions"]),
                b.text("title", "## A little about you"),
                b.text("why", "I use this only to work out an EMI that fits; nothing is saved in this demo.",
                       variant="caption"),
                b.row("row", ["income", "emi"]),
                b.text_field("income", "Monthly take-home (₹)", "/about/income", variant="number",
                             checks=[b.numeric_check("/about/income", "Enter your monthly income in rupees.", min=10000)]),
                b.text_field("emi", "Current EMIs per month (₹)", "/about/emi", variant="number",
                             checks=[b.numeric_check("/about/emi", "Enter 0 if you have none.", min=0)]),
                b.checkbox("salary", "My salary is credited to a Demo Bank account", "/about/salary_account"),
                b.checkbox("home", "I have a home loan with Demo Bank", "/about/home_loan"),
                b.row("actions", ["go"], justify="end"),
                *b.labelled_button("go", "See my options", "set_profile", variant="primary",
                                   context={"about": b.path("/about")}, user_message="Shared income details",
                                   checks=[b.numeric_check("/about/income", "Enter your monthly income.", min=10000),
                                           b.numeric_check("/about/emi", "Enter your current EMIs.", min=0)]),
            ]
            return [b.create_surface(sid, comps, {"about": {"income": "", "emi": 0, "salary_account": prof.salary_account,
                                                            "home_loan": prof.home_loan}})]
        want = f" for {inr(prof.amount)}" if prof.amount else ""
        return Turn(reply=f"Happy to help{want}. I just need your income to show what fits.",
                    messages=self._swap(session, "loan", build), notes=notes)

    def _offers(self, session: Session, prof: Profile, notes: list[str], keep=None) -> Turn:
        products = [p for p in PRODUCTS.values() if available(p, prof)]
        tenure = keep.tenure if keep else max(12, min(prof.tenure or 36, 60))
        rows, best_id, best_rate = [], products[0].id, 99.0
        for p in products:
            cap = best_amount(p, prof, tenure)
            rows.append({"product": p.name, "rate": f"{p.annual_rate:.2f}%",
                         "fee": "₹999 flat" if p.fee_pct == 0 else f"{p.fee_pct:g}% (min {inr(p.fee_min)})",
                         "tenure": f"{p.min_tenure}–{p.max_tenure} months", "max": round(cap)})
            if p.annual_rate < best_rate and cap >= max(prof.amount, MIN_AMOUNT):
                best_id, best_rate = p.id, p.annual_rate
        best = PRODUCTS[best_id]
        cap_all = max((r["max"] for r in rows), default=0)
        amount = keep.amount if keep else min(prof.amount or 3_00_000, best_amount(best, prof, tenure) or MIN_AMOUNT)
        amount = max(MIN_AMOUNT, round(amount / 10_000) * 10_000)
        slider_max = max(MIN_AMOUNT * 2, int(min(max(cap_all, prof.amount) * 1.2, 30_00_000) // 50_000 * 50_000))

        def build(sid: str) -> list[dict]:
            comps = [
                b.card("root", "body"),
                b.column("body", ["hdr", "profile", "offers", "cfg"]),
                b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
                b.text("title", "## Your loan options"),
                b.status_badge("badge", f"EMI up to {inr(prof.emi_capacity)} fits your income", tone="positive"
                               if prof.emi_capacity > 0 else "negative"),
                b.text("profile", f"Based on take-home {inr(prof.monthly_income)}/month and current EMIs "
                                  f"{inr(prof.existing_emi)}. Total EMIs are kept under {FOIR_LIMIT:.0%} of income. "
                                  "Tell me if anything has changed.", variant="caption"),
                b.data_table("offers", [{"key": "product", "label": "Product"}, {"key": "rate", "label": "Rate"},
                                        {"key": "fee", "label": "Processing fee"}, {"key": "tenure", "label": "Tenure"},
                                        {"key": "max", "label": f"Max for you at {tenure} months", "format": "currency"}],
                             b.path("/offers")),
                b.card("cfg", "cfg_body"),
                b.column("cfg_body", ["cfg_title", "product", "amount_row", "amount", "tenure", "quote_row",
                                      "summary", "actions"]),
                b.text("cfg_title", "### Shape your loan"),
                b.choice("product", "Product", "/loan/product", [(p.id, p.name) for p in products],
                         checks=[b.required_check("/loan/product", "Pick a product.")]),
                b.row("amount_row", ["amount_value", "tenure_value"], justify="spaceBetween"),
                b.text("amount_value", b.call("formatCurrency", value=b.path("/loan/amount"), currency="INR")),
                b.text("tenure_value", b.fmt("${/loan/tenure} months")),
                {"id": "amount", "component": "Slider", "label": "Amount", "min": MIN_AMOUNT, "max": slider_max,
                 "steps": int((slider_max - MIN_AMOUNT) / 10_000), "value": b.path("/loan/amount")},
                {"id": "tenure", "component": "Slider", "label": "Tenure (months)", "min": 12, "max": 120,
                 "steps": 18, "value": b.path("/loan/tenure")},
                b.row("quote_row", ["emi_tile", "cap_tile"]),
                # Live values: functions the renderer can't run, so it asks the agent (A2UI 1.0).
                b.kpi_tile("emi_tile", "Your EMI", agent_fn("quoteEmi")),
                b.kpi_tile("cap_tile", "EMI that fits your income", inr(prof.emi_capacity)),
                b.text("summary", agent_fn("quoteSummary"), variant="caption"),
                b.row("actions", ["review"], justify="end"),
                *b.labelled_button("review", "Review key facts", "review", variant="primary",
                                   context={"loan": b.path("/loan")}, user_message="Chose a loan to review",
                                   checks=[b.required_check("/loan/product", "Pick a product."),
                                           {"condition": agent_fn("checkAffordability"),
                                            "message": "This loan doesn't fit your income yet."}]),
            ]
            data = {"offers": rows, "loan": {"product": [keep.product.id if keep else best_id],
                                             "amount": amount, "tenure": tenure}}
            return [b.create_surface(sid, comps, data)]

        if prof.emi_capacity <= 0:
            reply = "Your current EMIs already use half your income, so I can't offer more credit right now."
        else:
            reply = (f"You can take up to **{inr(cap_all)}** over {tenure} months. "
                     f"I've started you on **{best.name}** at {best.annual_rate:.2f}%. Move the sliders to see the EMI.")
        return Turn(reply=reply, messages=self._swap(session, "loan", build), notes=notes)

    def _kfs(self, session: Session, q) -> Turn:
        rows = [
            {"item": "Loan amount", "value": inr(q.amount)},
            {"item": "Interest rate (fixed)", "value": f"{q.product.annual_rate:.2f}% per year"},
            {"item": "Annual percentage rate (APR), all-in", "value": f"{q.apr:.2f}%"},
            {"item": "Processing fee", "value": inr(q.fee)},
            {"item": "Net amount you receive", "value": inr(q.amount - q.fee)},
            {"item": "EMI", "value": f"{inr(q.emi)} × {q.tenure} months"},
            {"item": "Total interest", "value": inr(q.total_interest)},
            {"item": "Total you pay", "value": inr(q.total_payable)},
            {"item": "Cooling-off period", "value": f"{COOLING_OFF_DAYS} days to exit without penalty"},
            {"item": "Other charges", "value": "None beyond this statement"},
        ]
        docs = ["PAN card", "Aadhaar or passport for address", "Last 3 months' salary slips",
                "6 months' bank statement (not needed for salary account customers)"]

        def build(sid: str) -> list[dict]:
            comps = [
                b.card("root", "body"),
                b.column("body", ["hdr", "intro", "kfs", "docs_title", "docs", "c_kfs", "c_bureau", "actions"]),
                b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
                b.text("title", "## Key Fact Statement"),
                b.status_badge("badge", q.product.name),
                b.text("intro", "Please read these terms before you apply. The bank can't charge anything that isn't "
                                "listed here.", variant="caption"),
                b.data_table("kfs", [{"key": "item", "label": "Term"}, {"key": "value", "label": ""}], b.path("/kfs")),
                b.text("docs_title", "### Keep these ready"),
                b.text("docs", "\n".join(f"- {d}" for d in docs)),
                # The customer ticks these; the agent never does.
                b.checkbox("c_kfs", "I have read the Key Fact Statement", "/consent/kfs"),
                b.checkbox("c_bureau", "I agree to a credit bureau check for this application", "/consent/bureau"),
                b.row("actions", ["change", "submit"], justify="end"),
                *b.labelled_button("change", "Change loan", "change", variant="borderless"),
                *b.labelled_button("submit", "Submit application", "submit", variant="primary",
                                   context={"consent": b.path("/consent")}, user_message="Submitted the application",
                                   checks=[{"condition": b.path("/consent/kfs"), "message": "Confirm you've read the KFS."},
                                           {"condition": b.path("/consent/bureau"), "message": "Agree to the bureau check."}]),
            ]
            return [b.create_surface(sid, comps, {"kfs": rows, "consent": {"kfs": False, "bureau": False}})]

        return Turn(reply=f"Here are the key facts for {inr(q.amount)} over {q.tenure} months. "
                          "Nothing is submitted until you confirm.", messages=self._swap(session, "loan", build))

    def _received(self, session: Session, q, ref: str) -> Turn:
        def build(sid: str) -> list[dict]:
            comps = [
                b.card("root", "body"),
                b.column("body", ["hdr", "tiles", "next"]),
                b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
                b.text("title", "## Application received"),
                b.status_badge("badge", "Demo: not sent to any bank", tone="attention"),
                b.row("tiles", ["t_ref", "t_emi"]),
                b.kpi_tile("t_ref", "Reference", ref),
                b.kpi_tile("t_emi", "EMI", inr(q.emi), f"{q.tenure} months at {q.product.annual_rate:.2f}%"),
                b.text("next", "- A loan officer verifies your documents.\n- You get the sanction letter and the "
                               "signed Key Fact Statement by email.\n- Money is disbursed after you e-sign the agreement."),
            ]
            return [b.create_surface(sid, comps, {})]
        return Turn(reply=f"Done. Your application reference is **{ref}** (demo only).",
                    messages=self._swap(session, "loan", build))


def _first(v):
    return (v[0] if v else "") if isinstance(v, list) else (v or "")
