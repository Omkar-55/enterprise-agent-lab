"""Quality deviation: from an operator's report to a non-conformance report that can actually close.

    "Torque failures on line 3 brackets, 14 of 200 checked"
        ─► NCR surface: severity from the control plan, every suspect batch
           since the last passing check (shipped ones flagged), containment
           actions, likely root causes from history
    Rework / Sort / Scrap / Use as is (per batch) ─► "use as is" refused on a
           safety characteristic
    Choose (per root cause) ─► corrective action and effectiveness check planned
    Mark done (per action), Mark customer told ─► Close, only when the rules allow
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import LINES, llm_report, rule_report
from quality import (BATCHES, CONTROL_PLAN, DISPOSITIONS, HISTORY, NCR, NOW, PARTS, SHIPPED, Action, allowed_dispositions,
                     can_close, default_actions, plan_corrective, suspect_batches)

KIND = {"containment": "Containment", "correction": "Correction", "corrective": "Corrective action",
        "effectiveness": "Effectiveness check"}


class QualityDeviationAgent:
    title = "Quality deviation agent (A2UI)"
    greeting = ("Report a quality problem from the line, for example *\"Torque failures on line 3 brackets, 14 of 200 "
                "checked\"*. I'll open the non-conformance report, find every batch at risk, and plan containment and "
                "the fix.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That report is out of date.")
            n: NCR = st["ncr"]
            if n.closed:
                return Turn(reply=f"{n.id} is closed.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name == "dispose":
                return self._dispose(session, str(ctx.get("batch") or ""), str(ctx.get("how") or ""))
            if name == "root_cause":
                return self._cause(session, str(ctx.get("cause") or ""))
            if name == "done":
                return self._done(session, str(ctx.get("action") or ""))
            if name == "customer_told":
                return self._told(session)
            if name == "close":
                return self._close(session)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = message or ""
        notes: list[str] = []
        if llm.is_mock:
            r = rule_report(text)
        else:
            try:
                r = llm_report(llm, text)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                r = rule_report(text)
        missing = [w for w, v in (("part", r.part), ("failed check", r.characteristic), ("line", r.line)) if not v]
        if missing:
            return Turn(reply="I need the " + ", ".join(missing) + ". Parts: " + ", ".join(
                f"{v[0]} ({k})" for k, v in PARTS.items()) + "; lines: " + ", ".join(LINES) + ".", notes=notes)
        st["seq"] = st.get("seq", 0) + 1
        n = NCR(f"NCR-{4470 + st['seq']}", r.part, r.characteristic, r.line, NOW, r.defects, r.sample, text.strip())
        n.batches = suspect_batches(n.part, n.characteristic, n.line, n.found)
        n.actions = default_actions(n)
        return self._open(session, n, notes)

    # ------------------------------------------------------------ data
    def _data(self, st: dict) -> dict:
        n: NCR = st["ncr"]
        info = {b: (qty, start, end) for b, _, _, start, end, qty in BATCHES}
        allowed = allowed_dispositions(n)
        batches = [{"batch": bt, "head": f"**{bt}** · {info[bt][0]} units · made {info[bt][1][11:]} to {info[bt][2][11:]}",
                    "sub": (f"⚠️ Already shipped: {SHIPPED[bt]}. " if bt in SHIPPED else "On hold in the plant. ")
                           + (f"Disposition: {DISPOSITIONS[n.disposition[bt]]}." if bt in n.disposition else
                              "Disposition not decided."),
                    "state": "Decided" if bt in n.disposition else "On hold"} for bt in n.batches]
        causes = [{"cause": c, "head": f"**{c}**" + (" · chosen" if c == n.root_cause else ""),
                   "sub": f"Root cause {times} time{'s' if times > 1 else ''} before for {n.characteristic}. Usual fix: {fix}."}
                  for c, times, fix in HISTORY.get(n.characteristic, [])]
        acts = [{"action": a.id, "head": f"**{KIND[a.kind]}** · {a.text}",
                 "sub": f"{a.owner} · due {a.due:%a %d %b %H:%M}" if a.kind == "containment" else
                        f"{a.owner} · due {a.due:%a %d %b}",
                 "state": "✅ Done" if a.done else "○ Open"} for a in n.actions]
        rate = f"{n.defects / n.sample:.1%}" if n.defects is not None and n.sample else "Not given"
        problems = can_close(n)
        shipped = [bt for bt in n.batches if bt in SHIPPED]
        spec, cls = CONTROL_PLAN[(n.part, n.characteristic)]
        return {
            "status": "Closed" if n.closed else n.severity,
            "kpi": {"severity": n.severity, "rate": rate, "held": str(len(n.batches)),
                    "open": str(sum(not a.done for a in n.actions))},
            "headline": (f"Closed. Corrective action and effectiveness check are tracked." if n.closed else
                         ("Ready to close." if not problems else "To close: " + " ".join(problems))),
            "spec": f"Spec: {spec}. {cls.title()} characteristic on the control plan"
                    + (", so using affected parts as they are is not allowed." if cls == "safety" else "."),
            "batches": batches, "causes": causes or [{"cause": "", "head": "No history for this check.", "sub": ""}],
            "actions": acts,
            "dispo_help": "Allowed here: " + "; ".join(allowed.values()) + ".",
            "customer": (f"Dear {PARTS[n.part][1]} quality team,\n\nWe found a {n.characteristic} non-conformance on "
                         f"{PARTS[n.part][0]} ({n.part}) produced on {n.line} today. Batch "
                         f"{', '.join(shipped)} may be affected and has already shipped to you. Please hold it; our "
                         f"team will sort it at your site. Report {n.id}.\n\nRegards," if shipped else
                         "No affected batch has shipped, so the customer doesn't need to be told."),
            "told": "✅ Customer told" if n.customer_notified else ("○ Not yet" if shipped else "Not needed"),
        }

    def _open(self, session: Session, n: NCR, notes: list[str]) -> Turn:
        st = session.state
        st["ncr"] = n
        old, sid = st.get("sid"), session.new_surface_id("ncr")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        dispo_buttons = []
        ids = []
        for how, label in (("rework", "Rework"), ("sort", "Sort"), ("scrap", "Scrap"), ("use_as_is", "Use as is")):
            ids.append(f"b_{how}")
            dispo_buttons += b.labelled_button(f"b_{how}", label, "dispose", variant="borderless" if how != "sort" else None,
                                               context={"batch": b.path("batch"), "how": how},
                                               user_message=f"Disposition: {label.lower()}")
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "spec", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {n.id} · {PARTS[n.part][0]} · {n.characteristic} · {n.line}"),
            b.status_badge("badge", b.path("/status"), tone="negative" if n.cls == "safety" else "attention"),
            b.text("spec", b.path("/spec"), variant="caption"),
            b.row("kpis", ["k_sev", "k_rate", "k_held", "k_open"]),
            b.kpi_tile("k_sev", "Severity", b.path("/kpi/severity")),
            b.kpi_tile("k_rate", "Failure rate in sample", b.path("/kpi/rate")),
            b.kpi_tile("k_held", "Batches at risk", b.path("/kpi/held")),
            b.kpi_tile("k_open", "Open actions", b.path("/kpi/open")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Batches", "child": "bt_tab"}, {"title": "Root cause", "child": "causes"},
                {"title": "Actions", "child": "acts"}, {"title": "Customer", "child": "cust"},
                {"title": "Close", "child": "close_tab"}]},
            b.column("bt_tab", ["bt_help", "batches"]),
            b.text("bt_help", b.path("/dispo_help"), variant="caption"),
            {"id": "batches", "component": "List", "children": {"path": "/batches", "componentId": "bt_card"}},
            b.card("bt_card", "bt_body"),
            b.column("bt_body", ["bt_top", "bt_sub", "bt_row"]),
            b.row("bt_top", ["bt_head", "bt_state"], align="center", justify="spaceBetween"),
            b.text("bt_head", b.path("head")),
            b.status_badge("bt_state", b.path("state")),
            b.text("bt_sub", b.path("sub"), variant="caption"),
            b.row("bt_row", ids, justify="end"),
            *dispo_buttons,
            {"id": "causes", "component": "List", "children": {"path": "/causes", "componentId": "c_card"}},
            b.card("c_card", "c_body"),
            b.row("c_body", ["c_txt", "c_btn"], align="center", justify="spaceBetween"),
            b.column("c_txt", ["c_head", "c_sub"]),
            b.text("c_head", b.path("head")),
            b.text("c_sub", b.path("sub"), variant="caption"),
            *b.labelled_button("c_btn", "Choose", "root_cause", context={"cause": b.path("cause")},
                               user_message="Chose a root cause"),
            {"id": "acts", "component": "List", "children": {"path": "/actions", "componentId": "a_card"}},
            b.card("a_card", "a_body"),
            b.row("a_body", ["a_txt", "a_side"], align="center", justify="spaceBetween"),
            b.column("a_txt", ["a_head", "a_sub"]),
            b.text("a_head", b.path("head")),
            b.text("a_sub", b.path("sub"), variant="caption"),
            b.row("a_side", ["a_state", "a_btn"], align="center"),
            b.status_badge("a_state", b.path("state")),
            *b.labelled_button("a_btn", "Mark done", "done", variant="borderless", context={"action": b.path("action")},
                               user_message="Marked an action done"),
            b.column("cust", ["cu_help", "cu_text", "cu_row"]),
            b.text("cu_help", "A draft for the customer quality engineer to send. Nothing is sent from here.",
                   variant="caption"),
            b.text_field("cu_text", "Notification", "/customer", variant="longText"),
            b.row("cu_row", ["cu_state", "cu_btn"], align="center", justify="end"),
            b.status_badge("cu_state", b.path("/told")),
            *b.labelled_button("cu_btn", "Mark customer told", "customer_told", user_message="The customer has been told"),
            b.column("close_tab", ["cl_help", "cl_btn"]),
            b.text("cl_help", "Closing needs every batch decided, containment done, a root cause, a corrective action, "
                              "and the customer told if anything shipped.", variant="caption"),
            *b.labelled_button("cl_btn", "Close the report", "close", variant="primary", user_message="Closed the report"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        shipped = [bt for bt in n.batches if bt in SHIPPED]
        reply = (f"Opened {n.id}: {n.characteristic} on {PARTS[n.part][0]} ({n.line}) is a **{n.severity.lower()}** "
                 f"deviation ({n.cls} characteristic). {len(n.batches)} batches since the last passing check are on "
                 "hold" + (f", and {', '.join(shipped)} has already shipped to {PARTS[n.part][1]}" if shipped else "")
                 + ". Containment actions are on the Actions tab.")
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _update(self, st: dict, reply: str) -> Turn:
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _dispose(self, session: Session, bt: str, how: str) -> Turn:
        st = session.state
        n: NCR = st["ncr"]
        if bt not in n.batches:
            return Turn(reply="That batch isn't on this report.")
        allowed = allowed_dispositions(n)
        if how not in allowed:
            return Turn(reply=f"{n.characteristic[0].upper()}{n.characteristic[1:]} is a safety characteristic, so affected parts can't be used "
                              "as they are, even with a concession. Rework, sort or scrap.")
        n.disposition[bt] = how
        extra = " That needs the customer's written concession before anything ships." if how == "use_as_is" else ""
        return self._update(st, f"{bt}: {DISPOSITIONS[how].lower()}.{extra}")

    def _cause(self, session: Session, cause: str) -> Turn:
        st = session.state
        n: NCR = st["ncr"]
        if cause not in [c for c, _, _ in HISTORY.get(n.characteristic, [])]:
            return Turn(reply="That isn't one of the causes on file for this check.")
        n.root_cause = cause
        n.actions = [a for a in n.actions if a.kind not in ("corrective", "effectiveness")]
        plan_corrective(n)
        ca = next(a for a in n.actions if a.kind == "corrective")
        return self._update(st, f"Root cause: {cause.lower()}. Corrective action planned: {ca.text.lower()}, "
                                f"{ca.owner.lower()}, due {ca.due:%d %b}. An effectiveness check follows.")

    def _done(self, session: Session, aid: str) -> Turn:
        st = session.state
        n: NCR = st["ncr"]
        a = next((x for x in n.actions if x.id == aid), None)
        if a is None:
            return Turn(reply="That action isn't on this report.")
        if a.kind == "effectiveness" and not any(x.kind == "corrective" and x.done for x in n.actions):
            return Turn(reply="The effectiveness check comes after the corrective action is done.")
        a.done = True
        return self._update(st, f"Done: {a.text[0].lower()}{a.text[1:]}.")

    def _told(self, session: Session) -> Turn:
        st = session.state
        n: NCR = st["ncr"]
        if not any(bt in SHIPPED for bt in n.batches):
            return Turn(reply="Nothing affected has shipped, so there's no one to tell.")
        n.customer_notified = True
        for a in n.actions:
            if a.kind == "containment" and "Tell " in a.text:
                a.done = True
        return self._update(st, f"Recorded that {PARTS[n.part][1]} has been told.")

    def _close(self, session: Session) -> Turn:
        st = session.state
        n: NCR = st["ncr"]
        problems = can_close(n)
        if problems:
            return Turn(reply="Not yet: " + " ".join(problems))
        n.closed = True
        return self._update(st, f"{n.id} closed. The corrective action and effectiveness check stay tracked to their due dates.")
