"""Incident war room: alerts in, one live incident surface out.

    "show alerts"      ─► triage surface: alerts grouped into likely incidents,
                          each with a suspect service, evidence and severity
    Declare incident   ─► war room surface (tabs: overview, runbook, timeline,
                          status page). The agent runs the read-only runbook
                          checks itself; people do the rest.
    Advance 5 minutes  ─► the simulated clock moves; new signals arrive as
                          updateDataModel on the surfaces already on screen
    Run rollback       ─► only with the typed confirmation, checked in the
                          browser AND on the server
    Resolve            ─► only once the fix is verified and a postmortem owner
                          is named; the war room becomes a postmortem draft
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM
from a2ui_kit.server import Session, Turn

import comms
from incidents import (DEPLOYS, clock, OWNERS, can_resolve, correlate, error_rate, run_checks, runbook, severity,
                       visible_alerts)

START_MINUTE = 9
STEP_MINUTES = 5
WAR_ROOM_SEVERITIES = {"SEV1", "SEV2"}
CONFIRM = "ROLLBACK payments-gateway"
STATE_LABEL = {"todo": "○ To do", "done": "✅ Done"}
KIND_LABEL = {"check": "Agent checks", "action": "On-call does", "risky": "On-call, typed confirmation"}


class IncidentWarRoomAgent:
    title = "Incident war room agent (A2UI)"
    greeting = (
        f"It's {clock(START_MINUTE)} and alerts are firing. Say *\"show alerts\"* to see them grouped into likely "
        "incidents. Nothing here touches a real system; the clock, alerts and rollback are simulated."
    )

    # ------------------------------------------------------------------ entry
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if "minute" not in st:
            st.update(minute=START_MINUTE, rollback_at=None, incident=None, live=set(), triage=None, room=None,
                      tickets={})
        st["llm"] = llm
        if action:
            return self._on_action(session, action["action"])
        text = (message or "").lower()
        if any(w in text for w in ("advance", "later", "wait", "next")):
            return self._advance(session)
        return self._triage(session, "Here's what's firing, grouped by likely cause.")

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") not in st["live"]:
            return Turn(reply="That card is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        handlers = {
            "declare": lambda: self._declare(session, str(ctx.get("cluster_id"))),
            "advance": lambda: self._advance(session),
            "mark_network": lambda: self._mark_network(session),
            "rollback": lambda: self._rollback(session, str(ctx.get("confirm") or "")),
            "draft_update": lambda: self._draft(session, ctx.get("stage")),
            "publish_update": lambda: self._publish(session, ctx.get("comms") or {}),
            "resolve": lambda: self._resolve(session, str(ctx.get("owner") or "")),
        }
        if name not in handlers:
            return Turn(reply=f"I don't know how to handle '{name}'.")
        return handlers[name]()

    # ------------------------------------------------------------- triage
    def _clusters(self, st: dict):
        return correlate(visible_alerts(st["minute"], st["rollback_at"]))

    def _triage_data(self, st: dict) -> dict:
        clusters = self._clusters(st)
        items = []
        for c in clusters:
            sev, why = severity(c, st["minute"], st["rollback_at"])
            firing = sum(a["state"] == "firing" for a in c.alerts)
            declared = st["incident"] and st["incident"]["cluster"] == c.id
            ticket = st["tickets"].get(c.id)
            items.append({
                "id": c.id,
                "headline": f"**{sev}** · suspect **{c.suspect}** ({OWNERS.get(c.suspect, 'unowned')})",
                "services": "Alerts on: " + ", ".join(c.services),
                "alerts": [{"time": clock(a["minute"]), "service": a["service"], "alert": a["text"],
                            "state": "🔴 firing" if a["state"] == "firing" else "⚪ cleared"} for a in c.alerts],
                "evidence": " · ".join(c.evidence),
                "why": why,
                "status": ("Incident declared" if declared else f"Ticket raised for {ticket}" if ticket
                           else f"{firing} firing" if firing else "Cleared, no action"),
            })
        firing = sum(a["state"] == "firing" for a in visible_alerts(st["minute"], st["rollback_at"]))
        return {"now": clock(st["minute"]), "firing": str(firing), "groups": str(len(clusters)), "clusters": items}

    def _triage(self, session: Session, reply: str) -> Turn:
        st = session.state
        old, sid = st["triage"], session.new_surface_id("triage")
        st["triage"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "list", "foot"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Alert triage"),
            b.status_badge("badge", b.fmt("Now ${/now}"), tone="attention"),
            b.row("kpis", ["k_firing", "k_groups"]),
            b.kpi_tile("k_firing", "Alerts firing", b.path("/firing")),
            b.kpi_tile("k_groups", "Likely incidents", b.path("/groups")),
            {"id": "list", "component": "List", "children": {"path": "/clusters", "componentId": "c_card"}},
            b.card("c_card", "c_body"),
            b.column("c_body", ["c_head", "c_status", "c_svcs", "c_alerts", "c_evidence", "c_why", "c_actions"]),
            b.text("c_head", b.path("headline")),
            b.status_badge("c_status", b.path("status"), tone="attention"),
            b.text("c_svcs", b.path("services"), variant="caption"),
            b.data_table("c_alerts", [{"key": "time", "label": "Time"}, {"key": "service", "label": "Service"},
                                      {"key": "alert", "label": "Alert"}, {"key": "state", "label": "State"}],
                         b.path("alerts")),
            b.text("c_evidence", b.fmt("Evidence: ${evidence}"), variant="caption"),
            b.text("c_why", b.fmt("Severity: ${why}"), variant="caption"),
            b.row("c_actions", ["c_declare"], justify="end"),
            *b.labelled_button("c_declare", "Declare incident", "declare", variant="primary",
                               context={"cluster_id": b.path("id")}, user_message="Declared an incident"),
            b.row("foot", ["t_advance"], justify="end"),
            *b.labelled_button("t_advance", f"Advance {STEP_MINUTES} minutes (simulation)", "advance",
                               user_message=f"Advanced the clock {STEP_MINUTES} minutes"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._triage_data(st))]
        return Turn(reply=reply, messages=msgs)

    # ----------------------------------------------------------- war room
    def _declare(self, session: Session, cluster_id: str) -> Turn:
        st = session.state
        if st["incident"]:
            return Turn(reply=f"{st['incident']['id']} is already open. This demo runs one incident at a time.")
        cluster = next((c for c in self._clusters(st) if c.id == cluster_id), None)
        if cluster is None:
            return Turn(reply="That alert group has changed. Refresh the triage view.")
        sev, why = severity(cluster, st["minute"], st["rollback_at"])
        if sev == "SEV4":
            return Turn(reply="Everything in that group has cleared, so there's nothing to declare.")
        if sev not in WAR_ROOM_SEVERITIES:
            # Policy: war rooms are for SEV1 and SEV2. Lower severities go to the owning team's queue.
            team = OWNERS.get(cluster.suspect, "the owning team")
            st["tickets"][cluster.id] = team
            msgs = [b.update_data_model(st["triage"], self._triage_data(st))] if st["triage"] in st["live"] else []
            return Turn(reply=f"That's {sev}, so it doesn't get a war room. I've raised a ticket in the {team} queue "
                              "instead (demo).", messages=msgs)
        steps = runbook(cluster.suspect)
        run_checks(steps, cluster.suspect, st["minute"], st["rollback_at"])
        inc = {"id": "INC-2417", "cluster": cluster.id, "suspect": cluster.suspect, "services": cluster.services,
               "declared": st["minute"], "first_alert": min(a["minute"] for a in cluster.alerts),
               "severity": sev, "peak_sev": sev, "peak_rate": error_rate(st["minute"], None), "steps": steps,
               "stage": "Investigating", "evidence": cluster.evidence, "published": [], "resolved": None,
               "timeline": []}
        st["incident"] = inc
        self._log(st, f"{inc['id']} declared as {sev}: {why}")
        for s in steps:
            if s.state == "done":
                self._log(st, f"Agent checked: {s.title}. {s.finding}")
        impact, source = self._impact(st, "Investigating")
        inc["comms"] = {"stage": ["Investigating"], "draft": comms.draft("Investigating", inc["services"], sev, impact),
                        "source": source}
        old, sid = st["room"], session.new_surface_id("room")
        st["room"] = sid
        st["live"].add(sid)
        msgs = [b.create_surface(sid, self._room_components(), self._room_data(st))]
        if st["triage"] in st["live"]:
            msgs.append(b.update_data_model(st["triage"], self._triage_data(st)))
        deploy = next((d for d in DEPLOYS if d["service"] == cluster.suspect), None)
        found = (f"{cluster.suspect} {deploy['version']} went out {inc['first_alert'] - deploy['minute']} minutes "
                 "before the first alert. The rollback is yours to run." if deploy else "nothing deployed recently.")
        return Turn(reply=f"Declared **{inc['id']}** ({sev}). I've run the read-only checks: {found}", messages=msgs)

    def _room_data(self, st: dict) -> dict:
        inc = st["incident"]
        m, rb = st["minute"], st["rollback_at"]
        rate = error_rate(m, rb)
        steps = inc["steps"]
        network = next((s for s in steps if s.id == "network"), None)
        rollback = next((s for s in steps if s.id == "rollback"), None)
        return {
            "title": f"{inc['id']} · {inc['severity']} · {inc['suspect']}",
            "stage": inc["stage"],
            "kpi": {"sev": inc["severity"], "rate": f"{rate}%", "since": f"{m - inc['first_alert']} min",
                    "now": clock(m)},
            "why": severity_reason(st),
            "evidence": " · ".join(inc["evidence"]),
            "services": "Affected: " + ", ".join(inc["services"]),
            "steps": [{"step": s.title, "who": KIND_LABEL[s.kind], "state": STATE_LABEL[s.state],
                       "finding": s.finding or "–"} for s in steps],
            "network_state": "Done" if network and network.state == "done" else "Not done yet",
            "rollback_state": ("Rolled back at " + clock(rb)) if rb is not None else (
                "Ready when you are" if rollback else "No rollback in this runbook"),
            "confirm": "",
            "timeline": list(reversed(inc["timeline"])),
            "comms": inc["comms"],
            "owner": "",
        }

    def _room_components(self) -> list[dict]:
        return [
            b.card("root", "body"),
            b.column("body", ["hdr", "tabs", "foot"]),
            b.row("hdr", ["title", "stage"], align="center", justify="spaceBetween"),
            b.text("title", b.fmt("## ${/title}")),
            b.status_badge("stage", b.path("/stage"), tone="negative"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Overview", "child": "ov"}, {"title": "Runbook", "child": "rb"},
                {"title": "Timeline", "child": "tl"}, {"title": "Status page", "child": "sp"},
                {"title": "Resolve", "child": "rs"}]},
            # Overview
            b.column("ov", ["kpis", "why", "services", "evidence"]),
            b.row("kpis", ["k_sev", "k_rate", "k_since", "k_now"]),
            b.kpi_tile("k_sev", "Severity", b.path("/kpi/sev")),
            b.kpi_tile("k_rate", "Payment error rate", b.path("/kpi/rate")),
            b.kpi_tile("k_since", "Since first alert", b.path("/kpi/since")),
            b.kpi_tile("k_now", "Now", b.path("/kpi/now")),
            b.text("why", b.path("/why")),
            b.text("services", b.path("/services"), variant="caption"),
            b.text("evidence", b.fmt("Evidence: ${/evidence}"), variant="caption"),
            # Runbook
            b.column("rb", ["steps", "net_card", "rb_card"]),
            b.data_table("steps", [{"key": "step", "label": "Step"}, {"key": "who", "label": "Who"},
                                   {"key": "state", "label": "Status"}, {"key": "finding", "label": "Finding"}],
                         b.path("/steps")),
            b.card("net_card", "net_body"),
            b.column("net_body", ["net_title", "net_state", "net_btn"]),
            b.text("net_title", "### Card network check"),
            b.text("net_state", b.fmt("Status: ${/network_state}. Call the provider desk, then mark it done."),
                   variant="caption"),
            *b.labelled_button("net_btn", "Mark network check done", "mark_network",
                               user_message="Marked the card network check done"),
            b.card("rb_card", "rb_body"),
            b.column("rb_body", ["rb_title", "rb_state", "rb_help", "rb_confirm", "rb_btn"]),
            b.text("rb_title", "### Roll back payments-gateway"),
            b.text("rb_state", b.fmt("Status: ${/rollback_state}"), variant="caption"),
            b.text("rb_help", f"Type **{CONFIRM}** to enable the button. This is simulated; no system is touched."),
            b.text_field("rb_confirm", "Confirmation", "/confirm", placeholder=CONFIRM,
                         checks=[b.regex_check("/confirm", f"^{CONFIRM}$", "Type the confirmation exactly.")]),
            *b.labelled_button("rb_btn", "Run rollback", "rollback", variant="primary",
                               context={"confirm": b.path("/confirm")},
                               checks=[b.regex_check("/confirm", f"^{CONFIRM}$", "Type the confirmation first.")],
                               user_message="Ran the rollback"),
            # Timeline
            b.data_table("tl", [{"key": "time", "label": "Time"}, {"key": "what", "label": "What happened"}],
                         b.path("/timeline")),
            # Status page
            b.column("sp", ["sp_help", "sp_stage", "sp_regen", "sp_draft", "sp_source", "sp_publish"]),
            b.text("sp_help", "Code writes the status and next-update time. The impact sentence comes from the model "
                              "and is replaced if it promises a time, names a cause or quotes a number.",
                   variant="caption"),
            b.choice("sp_stage", "Stage", "/comms/stage", [(s, s) for s in comms.STAGES], chips=True),
            *b.labelled_button("sp_regen", "Redraft for this stage", "draft_update",
                               context={"stage": b.path("/comms/stage")}, user_message="Redrafted the update"),
            b.text_field("sp_draft", "Status page update", "/comms/draft", variant="longText",
                         checks=[b.required_check("/comms/draft", "The update can't be empty.")]),
            b.text("sp_source", b.fmt("Impact sentence from: ${/comms/source}"), variant="caption"),
            *b.labelled_button("sp_publish", "Publish update (demo)", "publish_update", variant="primary",
                               context={"comms": b.path("/comms")},
                               checks=[b.required_check("/comms/draft", "Write the update first.")],
                               user_message="Published a status page update"),
            # Resolve
            b.column("rs", ["rs_help", "rs_owner", "rs_btn"]),
            b.text("rs_help", "You can resolve once the error rate has stayed below 1% for 5 minutes."),
            b.text_field("rs_owner", "Postmortem owner", "/owner",
                         checks=[b.required_check("/owner", "Name a postmortem owner.")]),
            *b.labelled_button("rs_btn", "Resolve incident", "resolve", variant="primary",
                               context={"owner": b.path("/owner")},
                               checks=[b.required_check("/owner", "Name a postmortem owner.")],
                               user_message="Resolved the incident"),
            b.row("foot", ["advance"], justify="end"),
            *b.labelled_button("advance", f"Advance {STEP_MINUTES} minutes (simulation)", "advance",
                               user_message=f"Advanced the clock {STEP_MINUTES} minutes"),
        ]

    # ------------------------------------------------------------ actions
    def _advance(self, session: Session) -> Turn:
        st = session.state
        before = {a["id"]: a["state"] for a in visible_alerts(st["minute"], st["rollback_at"])}
        st["minute"] += STEP_MINUTES
        inc = st["incident"]
        notes, other = [], []
        for a in visible_alerts(st["minute"], st["rollback_at"]):
            note = (f"New alert on {a['service']}: {a['text']}" if a["id"] not in before else
                    f"Cleared: {a['service']} {a['text']}" if before[a["id"]] == "firing" and a["state"] == "cleared"
                    else None)
            if note:
                # Only the incident's own services go in its timeline.
                (notes if inc and a["service"] in inc["services"] else other).append(note)
        if inc and not inc["resolved"]:
            cluster = next((c for c in self._clusters(st) if c.id == inc["cluster"]), None)
            if cluster:
                sev, why = severity(cluster, st["minute"], st["rollback_at"])
                if sev != inc["severity"] and sev != "SEV4":
                    notes.append(f"Severity changed {inc['severity']} → {sev}: {why}")
                    inc["severity"] = sev
                    if sev < inc["peak_sev"]:
                        inc["peak_sev"] = sev
            inc["peak_rate"] = max(inc["peak_rate"], error_rate(st["minute"], st["rollback_at"]))
            was_verified = any(s.id == "verify" and s.state == "done" for s in inc["steps"])
            run_checks(inc["steps"], inc["suspect"], st["minute"], st["rollback_at"])
            if not was_verified and any(s.id == "verify" and s.state == "done" for s in inc["steps"]):
                notes.append("Agent verified: error rate below 1% for 5 minutes. You can resolve.")
            for n in notes:
                self._log(st, n)
        msgs = []
        if st["triage"] in st["live"]:
            msgs.append(b.update_data_model(st["triage"], self._triage_data(st)))
        if st["room"] in st["live"]:
            msgs.append(b.update_data_model(st["room"], self._room_data(st)))
        news = notes + other
        reply = f"It's now {clock(st['minute'])}. " + (" ".join(news) if news else "Nothing new.")
        return Turn(reply=reply, messages=msgs)

    def _step(self, st: dict, sid: str):
        return next((s for s in st["incident"]["steps"] if s.id == sid), None)

    def _mark_network(self, session: Session) -> Turn:
        st = session.state
        step = self._step(st, "network")
        if not step:
            return Turn(reply="This runbook has no network check.")
        step.state, step.finding = "done", "Provider desk confirms the card network is healthy (on-call)"
        self._log(st, "On-call confirmed the card network is healthy")
        return Turn(reply="Noted: the card network is healthy, which points back at our own change.",
                    messages=[b.update_data_model(st["room"], self._room_data(st))])

    def _rollback(self, session: Session, confirm: str) -> Turn:
        st = session.state
        inc = st["incident"]
        step = self._step(st, "rollback")
        if not step:
            return Turn(reply="This runbook has no rollback.")
        if st["rollback_at"] is not None:
            return Turn(reply="The rollback already ran.")
        if confirm.strip() != CONFIRM:
            return Turn(reply=f"Type **{CONFIRM}** exactly to run it.")
        deploy = self._step(st, "deploy")
        if not deploy or deploy.state != "done":
            return Turn(reply="Check the last deploy first, so we know what we're rolling back to.")
        st["rollback_at"] = st["minute"]
        d = DEPLOYS[0]
        step.state, step.finding = "done", f"{d['service']} {d['version']} → {d['previous']} at {clock(st['minute'])}"
        inc["stage"] = "Identified"
        self._log(st, f"On-call rolled back {d['service']} to {d['previous']} (simulated)")
        return Turn(reply=f"Rollback to {d['previous']} is running (simulated). Advance the clock to watch the error "
                          "rate. The status page draft can move to Identified.",
                    messages=[b.update_data_model(st["room"], self._room_data(st))])

    def _impact(self, st: dict, stage: str) -> tuple[str, str]:
        inc, llm = st["incident"], st["llm"]
        if llm.is_mock:
            return comms.rule_impact(inc["services"], stage), "rules (mock mode)"
        return comms.llm_impact(llm, inc["services"], stage, inc["severity"])

    def _stage_problem(self, st: dict, stage: str) -> str | None:
        inc = st["incident"]
        if stage not in comms.STAGES:
            return "Pick a stage."
        if stage == "Identified" and not any(s.id == "deploy" and s.state == "done" for s in inc["steps"]):
            return "Don't say Identified until the cause is confirmed."
        if stage == "Monitoring" and st["rollback_at"] is None:
            return "Monitoring means a fix is in place; run the rollback first."
        if stage == "Resolved" and not inc["resolved"]:
            return "Resolve the incident before telling customers it's resolved."
        return None

    def _draft(self, session: Session, stage) -> Turn:
        st = session.state
        stage = stage[0] if isinstance(stage, list) and stage else stage
        problem = self._stage_problem(st, str(stage))
        if problem:
            return Turn(reply=problem)
        inc = st["incident"]
        impact, source = self._impact(st, stage)
        inc["comms"] = {"stage": [stage], "draft": comms.draft(stage, inc["services"], inc["severity"], impact),
                        "source": source}
        return Turn(reply=f"Redrafted for **{stage}**. Edit it if you like, then publish.",
                    messages=[b.update_data_model(st["room"], self._room_data(st))])

    def _publish(self, session: Session, c: dict) -> Turn:
        st = session.state
        stage = c.get("stage")
        stage = stage[0] if isinstance(stage, list) and stage else stage
        text = str(c.get("draft") or "").strip()
        problem = self._stage_problem(st, str(stage))
        if problem:
            return Turn(reply=problem)
        if not text:
            return Turn(reply="The update is empty.")
        # People edit drafts too, so the same promise check runs on the final text.
        promise = next((p for p in comms._BLOCK[1:2] + comms._BLOCK[3:] if p.search(text)), None)
        if promise:
            return Turn(reply=f"Take out \"{promise.search(text).group(0)}\": status updates don't promise times "
                              "or compensation.")
        inc = st["incident"]
        inc["stage"] = stage if stage != "Resolved" else inc["stage"]
        inc["published"].append({"time": clock(st["minute"]), "stage": stage, "text": text})
        inc["comms"] = {"stage": [stage], "draft": text, "source": inc["comms"].get("source", "")}
        self._log(st, f"Status page update published ({stage}, demo)")
        return Turn(reply=f"Published the {stage} update (demo: nothing left this app).",
                    messages=[b.update_data_model(st["room"], self._room_data(st))])

    def _resolve(self, session: Session, owner: str) -> Turn:
        st = session.state
        inc = st["incident"]
        problems = can_resolve(inc["steps"], owner)
        if problems:
            return Turn(reply="Not yet. " + " ".join(problems))
        inc["resolved"] = st["minute"]
        inc["stage"] = "Resolved"
        inc["owner"] = owner.strip()
        self._log(st, f"Resolved. Postmortem owner: {inc['owner']}")
        old = st["room"]
        st["live"].discard(old)
        sid = session.new_surface_id("postmortem")
        st["live"].add(sid)
        msgs = [b.delete_surface(old), *self._postmortem(sid, st)]
        if st["triage"] in st["live"]:
            msgs.append(b.update_data_model(st["triage"], self._triage_data(st)))
        return Turn(reply=f"{inc['id']} is resolved. I've drafted the postmortem for {inc['owner']}.", messages=msgs)

    def _postmortem(self, sid: str, st: dict) -> list[dict]:
        inc = st["incident"]
        d = DEPLOYS[0]
        detect = inc["declared"] - inc["first_alert"]
        mitigate = st["rollback_at"] - inc["first_alert"]
        actions = [
            {"action": f"Canary {d['service']} releases to 5% of traffic with an automatic rollback on errors",
             "why": f"{d['version']} reached all traffic {inc['first_alert'] - d['minute']} min before the first alert"},
            {"action": "Page on payment error rate above 1%, not only on the 2% service alert",
             "why": f"Detection took {detect} min after the first alert"},
            {"action": "Link deploys to alerts in the triage view by default",
             "why": "The deploy was the strongest evidence and needed a manual check"},
        ]
        if inc["peak_sev"] == "SEV1":
            actions.append({"action": "Review why the incident reached SEV1 before mitigation",
                            "why": f"Error rate peaked at {inc['peak_rate']}%"})
        data = {
            "kpi": {"detect": f"{detect} min", "mitigate": f"{mitigate} min",
                    "total": f"{inc['resolved'] - inc['first_alert']} min", "peak": f"{inc['peak_rate']}%"},
            "summary": (f"{d['service']} {d['version']} ({d['change'].lower()}) caused card payment failures from "
                        f"{clock(inc['first_alert'])}. Checkout and the app failed with it. Rolling back to "
                        f"{d['previous']} at {clock(st['rollback_at'])} fixed it; resolved at {clock(inc['resolved'])}. "
                        f"Peak severity {inc['peak_sev']}."),
            "timeline": list(reversed(inc["timeline"])),
            "actions": actions,
            "owner": f"Owner: {inc['owner']} · Blameless format: describe systems and decisions, not people.",
        }
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "owner", "kpis", "summary", "a_title", "actions", "t_title", "timeline"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Postmortem draft: {inc['id']}"),
            b.status_badge("badge", "Resolved", tone="positive"),
            b.text("owner", b.path("/owner"), variant="caption"),
            b.row("kpis", ["k_detect", "k_mitigate", "k_total", "k_peak"]),
            b.kpi_tile("k_detect", "Time to declare", b.path("/kpi/detect")),
            b.kpi_tile("k_mitigate", "Time to mitigate", b.path("/kpi/mitigate")),
            b.kpi_tile("k_total", "Total duration", b.path("/kpi/total")),
            b.kpi_tile("k_peak", "Peak error rate", b.path("/kpi/peak")),
            b.text("summary", b.path("/summary")),
            b.text("a_title", "### Proposed action items"),
            b.data_table("actions", [{"key": "action", "label": "Action"}, {"key": "why", "label": "Because"}],
                         b.path("/actions")),
            b.text("t_title", "### Timeline"),
            b.data_table("timeline", [{"key": "time", "label": "Time"}, {"key": "what", "label": "What happened"}],
                         b.path("/timeline")),
        ]
        return [b.create_surface(sid, comps, data)]

    def _log(self, st: dict, what: str) -> None:
        st["incident"]["timeline"].append({"time": clock(st["minute"]), "what": what})


def severity_reason(st: dict) -> str:
    inc = st["incident"]
    rate = error_rate(st["minute"], st["rollback_at"])
    if inc["resolved"] is not None:
        return "Resolved."
    if rate < 1:
        return f"Recovering: payment errors at {rate}%."
    return f"{inc['severity']}: payments failing at {rate}% (SEV1 at 10% or more)."
