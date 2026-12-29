"""Claims intake agent: conversation in, A2UI surfaces out.

Flow (one surface per step; the old step is deleted so the chat reads top-down):

    customer story ──plan──► intake form (pre-filled, only governed fields)
        submit ──business rules──► review card (triage badge, documents list)
            ├─ "Edit details" ──► form again, answers kept
            └─ "File claim"   ──► confirmation (reference, next steps)

`UI_MODE=compiled` (default): the planner returns a field plan and Python
compiles it to A2UI. `UI_MODE=freeform`: the LLM writes the A2UI components
itself; they are validated with the official library, repaired once with the
error text, and replaced by the compiled form if still invalid.
"""

from __future__ import annotations

import re

import json
import os
import random
from datetime import date

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn
from a2ui_kit.validator import catalog_instructions, SurfaceValidator

from fields import CLAIM_TYPES, Field, fields_for
from planner import TYPE_KEYWORDS, Plan, llm_plan, rule_plan

FAST_TRACK_LIMIT = 50_000  # ₹; a business rule owned by claims ops, not by the model


class ClaimsIntakeAgent:
    title = "Claims intake agent (A2UI)"
    greeting = (
        "Hi, I can help you start an insurance claim. Tell me what happened in your own words, "
        "for example: *\"Someone rear-ended my car at Silk Board junction yesterday evening. Bumper and tail "
        "light are broken, no one was hurt. Policy MTR-2291-4410, car KA05MN4821.\"*"
    )

    def __init__(self, today: date | None = None) -> None:
        self.today = today
        self.ui_mode = os.getenv("UI_MODE", "compiled").lower()

    # ------------------------------------------------------------------ entry
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        if action:
            return self._on_action(session, action["action"])
        return self._on_message(session, llm, message or "")

    def _today(self) -> date:
        return self.today or date.today()

    # --------------------------------------------------------------- messages
    def _on_message(self, session: Session, llm: LLM, text: str) -> Turn:
        notes: list[str] = []
        plan: Plan
        open_claim = session.state.get("claim_type") and session.state.get("stage") in {"form", "review"}
        if not open_claim and not any(re.search(p, text.lower()) for p in TYPE_KEYWORDS.values()):
            # Nothing that sounds like an incident yet: ask, rather than open an empty motor claim.
            return Turn(reply="Tell me what happened, in your own words: what, when and where. For example "
                              "*\"My car was rear-ended at Silk Board junction yesterday\"* or *\"My father was "
                              "admitted to hospital on Monday\"*.")
        if llm.is_mock:
            plan = rule_plan(text, self._today())
        else:
            try:
                plan = llm_plan(llm, text, self._today())
            except LLMError as exc:
                notes.append(f"LLM planner failed, used rules instead: {exc}")
                plan = rule_plan(text, self._today())

        st = session.state
        if st.get("claim_type") and st.get("stage") in {"form", "review"}:
            # Follow-up message on an open claim: merge, don't start over.
            plan.answers = {**st["answers"], **{k: v for k, v in plan.answers.items() if k != "description"}}
            plan.claim_type = st["claim_type"]
        st.update(claim_type=plan.claim_type, answers=plan.answers, stage="form")

        messages = self._close_current(session)
        surface_id = session.new_surface_id("claim")
        form_msgs, mode = self._form(session, llm, surface_id, plan, notes)
        messages += form_msgs
        st["surface"] = surface_id
        captured = len([k for k in plan.answers if k != "description"])
        reply = plan.summary or f"I've started a {CLAIM_TYPES[plan.claim_type].lower()} claim."
        if captured:
            reply += " Check what I filled in and add the rest below."
        return Turn(reply=reply, messages=messages, notes=notes, ui_mode=mode)

    # ---------------------------------------------------------------- actions
    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        name = act.get("name")
        if act.get("surfaceId") != st.get("surface"):
            return Turn(reply="That card is out of date. Please use the latest one below.")

        if name == "submit_details":
            claim = act.get("context", {}).get("claim") or {}
            st["answers"] = self._normalise(st["claim_type"], claim)
            missing = self._newly_required(st["claim_type"], st["answers"])
            if missing:
                plan = Plan(st["claim_type"], st["answers"])
                messages = self._close_current(session)
                sid = session.new_surface_id("claim")
                st["surface"] = sid
                form, mode = self._compiled_form(sid, plan, highlight=missing)
                labels = ", ".join(f.label.lower() for f in missing)
                return Turn(reply=f"Thanks. Based on your answers I need a little more: {labels}.",
                            messages=messages + form, ui_mode=mode)
            problems = self._business_checks(st["answers"])
            if problems:
                return Turn(reply="I couldn't accept that yet: " + " ".join(problems))
            st["stage"] = "review"
            messages = self._close_current(session)
            sid = session.new_surface_id("claim")
            st["surface"] = sid
            return Turn(reply="Here's your claim summary. Nothing is filed until you confirm.",
                        messages=messages + self._review(sid, st["claim_type"], st["answers"]))

        if name == "edit_details":
            st["stage"] = "form"
            messages = self._close_current(session)
            sid = session.new_surface_id("claim")
            st["surface"] = sid
            form, mode = self._compiled_form(sid, Plan(st["claim_type"], st["answers"]))
            return Turn(reply="No problem, edit anything below.", messages=messages + form, ui_mode=mode)

        if name == "file_claim":
            st["stage"] = "filed"
            ref = f"CLM-{self._today():%y%m%d}-{random.randint(1000, 9999)}"
            st["reference"] = ref
            messages = self._close_current(session)
            sid = session.new_surface_id("claim")
            st["surface"] = sid
            return Turn(reply=f"Your claim is registered as **{ref}** (demo only, nothing was sent to an insurer).",
                        messages=messages + self._confirmation(sid, ref, st["claim_type"], st["answers"]))

        return Turn(reply=f"I don't know how to handle '{name}'.")

    # -------------------------------------------------------------- surfaces
    def _close_current(self, session: Session) -> list[dict]:
        sid = session.state.get("surface")
        return [b.delete_surface(sid)] if sid else []

    def _form(self, session: Session, llm: LLM, sid: str, plan: Plan, notes: list[str]) -> tuple[list[dict], str]:
        if self.ui_mode == "freeform" and not llm.is_mock:
            msgs = self._freeform_form(session, llm, sid, plan, notes)
            if msgs:
                return msgs, "freeform"
        elif self.ui_mode == "freeform":
            notes.append("UI_MODE=freeform needs a real LLM; mock mode uses the compiled form.")
        return self._compiled_form(sid, plan)

    def _compiled_form(self, sid: str, plan: Plan, highlight: list[Field] | None = None) -> tuple[list[dict], str]:
        fs = fields_for(plan.claim_type, plan.answers)
        highlight_keys = {f.key for f in (highlight or [])}
        captured = len([f for f in fs if plan.answers.get(f.key)])
        comps: list[dict] = []
        body_ids: list[str] = ["hdr"]
        comps += [
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {CLAIM_TYPES[plan.claim_type]} claim"),
            b.status_badge("badge", f"{captured} of {len(fs)} details captured",
                           tone="positive" if captured == len(fs) else "attention"),
        ]
        if highlight_keys:
            comps.append(b.text("needmore", "Please fill in the highlighted questions: " +
                                ", ".join(f.label for f in highlight or [])))
            body_ids.append("needmore")
        required_checks: list[dict] = []
        for f in fs:
            fid = f"f_{f.key}"
            body_ids.append(fid)
            comps.append(self._field_component(f, fid))
            if f.required:
                required_checks.append(b.required_check(f"/claim/{f.key}", f"{f.label} is required."))
        comps += [b.divider("div1"), b.text("privacy", "Your details are used only to process this claim.", variant="caption")]
        body_ids += ["div1", "privacy", "actions"]
        comps.append(b.row("actions", ["submit"], justify="end"))
        comps += b.labelled_button("submit", "Review claim", "submit_details", variant="primary",
                                   context={"claim": b.path("/claim")}, checks=required_checks,
                                   user_message="Submitted claim details")
        comps.insert(0, b.column("body", body_ids))
        comps.insert(0, b.card("root", "body"))
        return [b.create_surface(sid, comps, {"claim": self._data_model(fs, plan.answers)})], "compiled"

    def _field_component(self, f: Field, fid: str) -> dict:
        p = f"/claim/{f.key}"
        checks = []
        if f.required:
            checks.append(b.required_check(p, f"{f.label} is required."))
        if f.pattern:
            checks.append(b.regex_check(p, f.pattern, f.pattern_message or "Check the format."))
        label = f.label + ("" if f.required else " (optional)")
        if f.kind == "choice":
            return b.choice(fid, label, p, list(f.options), chips=True, checks=checks or None)
        if f.kind == "date":
            return b.date_input(fid, label, p, max=self._today().isoformat(), checks=checks or None)
        if f.kind == "number":
            checks.append(b.numeric_check(p, "Enter an amount in rupees.", min=0))
            return b.text_field(fid, label, p, variant="number", placeholder=f.placeholder, checks=checks)
        variant = "longText" if f.kind == "longText" else "shortText"
        return b.text_field(fid, label, p, variant=variant, placeholder=f.placeholder, checks=checks or None)

    def _data_model(self, fs: list[Field], answers: dict[str, str]) -> dict:
        out: dict[str, object] = {}
        for f in fs:
            v = answers.get(f.key, "")
            out[f.key] = ([v] if v else []) if f.kind == "choice" else v
        return out

    def _review(self, sid: str, claim_type: str, answers: dict[str, str]) -> list[dict]:
        fs = fields_for(claim_type, answers)
        triage, tone, why = self._triage(claim_type, answers)
        rows = [{"field": f.label, "answer": self._display(f, answers.get(f.key, ""))} for f in fs if answers.get(f.key)]
        docs = self._documents(claim_type, answers)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "why", "table", "docs_title", "docs", "consent", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Review your claim"),
            b.status_badge("badge", triage, tone=tone),
            b.text("why", why, variant="caption"),
            b.data_table("table", [{"key": "field", "label": "Question"}, {"key": "answer", "label": "Your answer"}],
                         b.path("/review/rows")),
            b.text("docs_title", "### Documents to keep ready"),
            b.text("docs", "\n".join(f"- {d}" for d in docs)),
            b.checkbox("consent", "I confirm these details are correct to the best of my knowledge.", "/review/consent",
                       checks=[b.required_check("/review/consent", "Please confirm the details.")]),
            b.row("actions", ["edit", "file"], justify="end"),
            *b.labelled_button("edit", "Edit details", "edit_details", variant="borderless",
                               user_message="Edit claim details"),
            *b.labelled_button("file", "File claim", "file_claim", variant="primary",
                               checks=[{"condition": b.path("/review/consent"), "message": "Tick the confirmation to file."}],
                               user_message="File the claim"),
        ]
        # The consent box is a customer's own declaration: the agent shows it, the person ticks it.
        return [b.create_surface(sid, comps, {"review": {"rows": rows, "consent": False}})]

    def _confirmation(self, sid: str, ref: str, claim_type: str, answers: dict[str, str]) -> list[dict]:
        triage, tone, _ = self._triage(claim_type, answers)
        sla = "within 2 working days" if triage == "Fast-track" else "within 24 hours to book a surveyor visit"
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "ref", "next_title", "next"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Claim registered"),
            b.status_badge("badge", triage, tone=tone),
            b.kpi_tile("ref", "Claim reference", b.path("/ref")),
            b.text("next_title", "### What happens next"),
            b.text("next", f"- A claims handler will contact you {sla}.\n"
                           "- Upload the documents listed earlier when you get the SMS link.\n"
                           "- Track status any time with your claim reference."),
        ]
        return [b.create_surface(sid, comps, {"ref": ref})]

    # -------------------------------------------------------- freeform path
    def _freeform_form(self, session: Session, llm: LLM, sid: str, plan: Plan, notes: list[str]) -> list[dict] | None:
        fs = fields_for(plan.claim_type, plan.answers)
        spec = [{"key": f.key, "label": f.label, "kind": f.kind, "required": f.required,
                 "options": [v for v, _ in f.options], "pattern": f.pattern} for f in fs]
        system = (
            "You write A2UI v1.0 UI components (JSON) for an insurance claim intake form. "
            "Return {\"components_json\": \"<JSON array of components>\"}. Rules: the top component has id 'root'; "
            "every component must be reachable from root; bind each field to /claim/<key>; choice fields bind to a "
            "string array; add @checks for required fields and patterns; include a primary Button whose action event "
            "is named 'submit_details' with context {\"claim\": {\"@path\": \"/claim\"}}. Use only these catalogs:\n\n"
            + catalog_instructions()
        )
        user = json.dumps({"claim_type": plan.claim_type, "fields": spec})
        schema = {"type": "object", "properties": {"components_json": {"type": "string"}},
                  "required": ["components_json"], "additionalProperties": False}
        data = {"claim": self._data_model(fs, plan.answers)}
        feedback = ""
        for attempt in (1, 2):
            try:
                raw = llm.complete_json(system, user + feedback, schema)
                comps = json.loads(raw["components_json"])
            except (LLMError, ValueError, KeyError, TypeError) as exc:
                notes.append(f"freeform attempt {attempt} failed: {exc}")
                continue
            msgs = [b.create_surface(sid, comps, data)]
            errors = _dry_run(session.validator, msgs)
            if not errors:
                notes.append(f"freeform UI accepted on attempt {attempt}")
                return msgs
            notes.append(f"freeform attempt {attempt} rejected by A2UI validator: {errors[0]['error']['message']}")
            feedback = "\n\nYour previous output was rejected: " + "; ".join(e["error"]["message"] for e in errors)
        notes.append("Fell back to the compiled form.")
        return None

    # ------------------------------------------------------- business rules
    def _normalise(self, claim_type: str, claim: dict) -> dict[str, str]:
        out: dict[str, str] = {}
        for f in fields_for(claim_type, {k: (v[0] if isinstance(v, list) and v else v) for k, v in claim.items()}):
            v = claim.get(f.key, "")
            if isinstance(v, list):
                v = v[0] if v else ""
            out[f.key] = str(v).strip()
        # keep conditional answers already given
        for k, v in claim.items():
            if k not in out:
                out[k] = (v[0] if isinstance(v, list) and v else str(v)).strip() if v else ""
        return {k: v for k, v in out.items() if v}

    def _newly_required(self, claim_type: str, answers: dict[str, str]) -> list[Field]:
        return [f for f in fields_for(claim_type, answers) if f.required and f.when and not answers.get(f.key)]

    def _business_checks(self, a: dict[str, str]) -> list[str]:
        problems = []
        today = self._today()
        for key in ("incident_date", "admission_date"):
            if a.get(key):
                try:
                    if date.fromisoformat(a[key][:10]) > today:
                        problems.append("The date can't be in the future.")
                except ValueError:
                    problems.append("Please pick a valid date.")
        if a.get("estimated_cost"):
            try:
                if float(a["estimated_cost"]) <= 0:
                    problems.append("The amount should be more than zero.")
            except ValueError:
                problems.append("The amount should be a number.")
        return problems

    def _triage(self, claim_type: str, a: dict[str, str]) -> tuple[str, str, str]:
        amount = float(a.get("estimated_cost") or 0)
        reasons = []
        if a.get("injuries") == "yes":
            reasons.append("someone was injured")
        if a.get("third_party_involved") == "yes" and not a.get("police_report_number"):
            reasons.append("another party is involved and there's no police report number yet")
        if amount > FAST_TRACK_LIMIT:
            reasons.append(f"the amount is above ₹{FAST_TRACK_LIMIT:,}")
        if a.get("peril") == "theft":
            reasons.append("theft claims need a surveyor visit")
        if reasons:
            return "Needs adjuster review", "attention", "An adjuster will review this because " + "; ".join(reasons) + "."
        return "Fast-track", "positive", "This qualifies for fast-track settlement under the current rules."

    def _documents(self, claim_type: str, a: dict[str, str]) -> list[str]:
        docs = {
            "motor": ["Photos of the damage", "Registration certificate (RC)", "Driving licence of the driver"],
            "health": ["Hospital bills and discharge summary", "Doctor's prescription", "ID proof of the patient"],
            "home": ["Photos of the damage", "Purchase invoices for damaged items"],
            "travel": ["Boarding pass and ticket", "Passport pages with travel stamps"],
        }[claim_type]
        if a.get("police_report_number") or a.get("third_party_involved") == "yes" or a.get("peril") == "theft":
            docs.append("Copy of the FIR / police report")
        if a.get("issue_type") == "baggage":
            docs.append("Property irregularity report (PIR) from the airline")
        return docs

    def _display(self, f: Field, v: str) -> str:
        if f.kind == "choice":
            return dict(f.options).get(v, v)
        if f.kind == "number" and v:
            try:
                return f"₹{float(v):,.0f}"
            except ValueError:
                return v
        return v


def _dry_run(validator: SurfaceValidator, msgs: list[dict]) -> list[dict]:
    """Check messages against current state without committing them."""
    probe = SurfaceValidator()
    probe._history = list(validator._history)
    return probe.check(msgs)
