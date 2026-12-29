"""Workspace composer: describe the screen you want, the model builds it.

Unlike the other demos, the model writes the A2UI components itself (freeform
generative UI). `composer.py` puts every draft through a set of gates and asks
the model to repair failures. Each answer shows two surfaces: the workspace,
and a small guardrail report with every attempt.
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM
from a2ui_kit.server import Session, Turn
from a2ui_kit.validator import SurfaceValidator

from composer import Composition, compose
from datasets import snapshot


class WorkspaceComposerAgent:
    title = "Workspace composer (freeform A2UI)"
    greeting = (
        "Describe the screen your ops team needs and I'll build it from today's data. For example *\"a screen for "
        "the escalation desk: open escalations I can assign, today's KPIs, and a way to page on-call\"*."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("data", snapshot())
        st.setdefault("refreshes", 0)
        if action:
            return self._on_action(session, action["action"])
        old = [s for s in (st.get("surface"), st.get("report")) if s]
        sid, rid = session.new_surface_id("ws"), session.new_surface_id("report")
        msgs = [b.delete_surface(s) for s in old]
        # Drafts are checked against the state after the old surfaces are gone.
        after_delete = SurfaceValidator()
        after_delete._history = list(session.validator._history) + msgs
        comp = compose(message or "", llm, st["data"], sid, after_delete)
        st.update(surface=sid, report=rid)
        msgs += comp.messages + self._report(rid, comp, llm)
        reply = self._summary(comp)
        if comp.source == "recorded":
            reply += " (Mock mode: no model is connected, so this is the closest of three recorded layouts.)"
        return Turn(reply=reply, messages=msgs, ui_mode="freeform",
                    notes=[f"attempt {a.number}: {'valid' if a.ok else '; '.join(a.errors)}" for a in comp.attempts])

    def _summary(self, comp: Composition) -> str:
        n = len(comp.attempts)
        if comp.source == "fallback":
            return ("I couldn't produce a screen that passed every check, so here's the safe default layout. "
                    "The report below shows what failed.")
        if comp.first_pass:
            return f"Here's **{comp.title}**. The first draft passed every check."
        return f"Here's **{comp.title}**. The first draft was rejected; attempt {n} passed every check."

    def _report(self, rid: str, comp: Composition, llm: LLM) -> list[dict]:
        rows = [{"attempt": a.number, "result": "✅ Shown" if a.ok else "❌ Rejected",
                 "problems": "; ".join(a.errors) if a.errors else "None"} for a in comp.attempts]
        src = {"llm": f"{llm.provider} · {llm.model}", "recorded": "recorded drafts (mock mode, no model)",
               "fallback": "safe default layout"}[comp.source]
        comps = [
            b.card("root", "body"),
            b.column("body", ["t", "src", "tbl"]),
            b.text("t", "### Guardrail report"),
            b.text("src", f"Drafts from {src}. Gates: A2UI catalog validation, data-binding check, action allow-list.",
                   variant="caption"),
            b.data_table("tbl", [{"key": "attempt", "label": "#", "format": "number"},
                                 {"key": "result", "label": "Result"}, {"key": "problems", "label": "Problems found"}],
                         b.path("/rows")),
        ]
        return [b.create_surface(rid, comps, {"rows": rows})]

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") != st.get("surface"):
            return Turn(reply="That workspace is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        if name == "refresh_data":
            st["refreshes"] += 1
            st["data"] = snapshot(jitter=True, seed=st["refreshes"])
            return Turn(reply="Refreshed today's numbers.",
                        messages=[b.update_data_model(st["surface"], st["data"], "/data")])
        if name == "assign_escalation":
            esc_id = str(ctx.get("id") or "")
            rows = st["data"]["escalations"]
            row = next((r for r in rows if r["id"] == esc_id), None)
            if not row:
                return Turn(reply=f"I can't find escalation {esc_id or '(none)'}.")
            row["owner"] = "You"
            return Turn(reply=f"Assigned {esc_id} to you.",
                        messages=[b.update_data_model(st["surface"], rows, "/data/escalations")])
        if name == "page_oncall":
            oc = st["data"]["oncall"]
            return Turn(reply=f"This would page **{oc['name']}** ({oc['team']}). Demo only: nothing was sent. "
                              "In production this step asks for confirmation first.")
        if name == "export_csv":
            path = str(ctx.get("dataset") or "")
            key = path.removeprefix("/data/")
            rows = st["data"].get(key)
            if not isinstance(rows, list) or not rows:
                return Turn(reply="I can only export a list dataset.")
            head = ",".join(rows[0])
            preview = "\n".join(",".join(str(r[k]) for k in rows[0]) for r in rows[:3])
            return Turn(reply=f"Prepared a CSV of {len(rows)} rows from {path}. First lines:\n\n"
                              f"```\n{head}\n{preview}\n```")
        return Turn(reply=f"'{name}' isn't an allowed action.")
