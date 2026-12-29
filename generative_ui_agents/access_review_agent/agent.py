"""Quarterly user access review: recommendations from rules, decisions from the reviewer, conflicts enforced.

    "Start the review" ─► review surface: each person's access with a
           recommendation and its reason (leaver, mover, unused, conflict)
    Keep / Revoke / Keep with control (per access item) ─► the server refuses
           keeping both sides of a conflict without a documented control, and
           keeping anything for a leaver
    "Accept recommendations" ─► applies the clear keeps and revokes; the
           judgment calls stay with the reviewer
    Certify ─► only when every item is decided and every conflict resolved;
           revocation tickets drafted and an audit summary written (and checked)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM
from a2ui_kit.server import Session, Turn

from narrative import facts, llm_summary, rule_summary
from review import (CAMPAIGN, DUE, REVIEWER, SOD, can_certify, decide, ent_label, progress, recommend,
                    unresolved_conflicts, users)

DECIDED = {"keep": "✅ Keep", "revoke": "🗑 Revoke", "keep_control": "🛡 Keep with control"}
REC = {"keep": "Suggest keep", "revoke": "Suggest revoke", "review": "✍️ Your call"}
STATUS = {"active": "Active", "left": "Left", "moved": "Moved team"}


class AccessReviewAgent:
    title = "Access review agent (A2UI)"
    greeting = (f"I'll take you through the {CAMPAIGN}. Every recommendation comes with its reason; you decide. "
                "Say *\"Start the review\"*.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That review screen is out of date.")
            if st.get("certified"):
                return Turn(reply="This review is certified and locked.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name in ("keep", "revoke", "keep_control"):
                return self._decide(session, str(ctx.get("user") or ""), str(ctx.get("ent") or ""), name)
            if name == "accept_all":
                return self._accept(session)
            if name == "certify":
                return self._certify(session, llm)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        t = (message or "").lower()
        if "users" not in st or any(w in t for w in ("start", "open", "restart")):
            return self._open(session)
        if "accept" in t and "recommend" in t:
            return self._accept(session)
        if "certify" in t:
            return self._certify(session, llm)
        if "conflict" in t:
            c = unresolved_conflicts(st["users"])
            return Turn(reply=("Open conflicts: " + "; ".join(c) + ".") if c else "No open conflicts.")
        who = next((u for u in st["users"] if u.name.split()[0].lower() in t), None)
        if who:
            return Turn(reply=f"{who.name}, {who.role} ({STATUS[who.status].lower()}). "
                              + " ".join(f"{ent_label(g.ent)}: {recommend(who, g)[1]}" for g in who.grants))
        return Turn(reply="You can say \"accept recommendations\", \"show conflicts\", a person's name, or \"certify\".")

    # ------------------------------------------------------------ data
    def _data(self, st: dict) -> dict:
        us = st["users"]
        p = progress(us)
        people = []
        for u in us:
            rows = []
            for g in u.grants:
                rec, why = recommend(u, g)
                used = "never used" if g.last_used is None else f"last used {g.last_used:%d %b}"
                rows.append({"user": u.id, "ent": g.ent,
                             "label": f"**{ent_label(g.ent)}** · {used} · granted {g.granted:%b %Y} ({g.via})",
                             "why": why + (f" Control: {g.control}" if g.control else ""),
                             "state": DECIDED[g.decision] if g.decision else REC[rec]})
            people.append({"head": f"**{u.name}** · {u.role} · {STATUS[u.status]}",
                           "note": u.note or f"{len(u.grants)} access items", "grants": rows})
        problems = can_certify(us)
        if st.get("certified"):
            status, headline = "Certified", f"Certified on {st['certified']}. Revocation tickets are drafted for IT."
        elif not problems:
            status, headline = "Ready", "Every item is decided and every conflict resolved. Ready to certify."
        else:
            open_c = len(unresolved_conflicts(us))
            first = problems[0] if "decision" in problems[0] else ""
            status, headline = "In review", (first + (f" {open_c} conflict{'s are' if open_c > 1 else ' is'} still open, "
                                                      "listed on the Conflicts tab." if open_c else "")).strip()
        conflict_rows = []
        for u in us:
            for a, bb, risk, control in SOD:
                ga = next((g for g in u.grants if g.ent == a), None)
                gb = next((g for g in u.grants if g.ent == bb), None)
                if ga and gb:
                    resolved = ("revoked" if "revoke" in (ga.decision, gb.decision) else
                                "control recorded" if "keep_control" in (ga.decision, gb.decision) else "open")
                    conflict_rows.append({"who": u.name, "pair": f"{ent_label(a)} + {ent_label(bb)}",
                                          "risk": f"One person {risk}", "state": resolved})
        return {
            "status": status, "headline": headline,
            "kpi": {"done": f"{p['done']} of {p['total']}", "revoke": str(p["revoke"]),
                    "sod": str(p["sod_open"]), "controls": str(p["controls"])},
            "people": people,
            "conflicts": conflict_rows or [{"who": "None", "pair": "", "risk": "", "state": ""}],
            "tickets": st.get("tickets") or [{"ticket": "Drafted when the review is certified.", "who": "", "access": ""}],
            "summary": st.get("summary") or "Written when the review is certified.",
        }

    def _open(self, session: Session) -> Turn:
        st = session.state
        st.update({"users": users(), "certified": "", "tickets": [], "summary": ""})
        old, sid = st.get("sid"), session.new_surface_id("review")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "headline", "tabs", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {CAMPAIGN}"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("sub", f"Reviewer: {REVIEWER} · due {DUE:%a %d %b}", variant="caption"),
            b.row("kpis", ["k_done", "k_rev", "k_sod", "k_ctrl"]),
            b.kpi_tile("k_done", "Decided", b.path("/kpi/done")),
            b.kpi_tile("k_rev", "To revoke", b.path("/kpi/revoke")),
            b.kpi_tile("k_sod", "Open conflicts", b.path("/kpi/sod")),
            b.kpi_tile("k_ctrl", "Kept with control", b.path("/kpi/controls")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "People", "child": "people"}, {"title": "Conflicts", "child": "conflicts"},
                {"title": "Revocation tickets", "child": "tickets"}, {"title": "Audit summary", "child": "summary"}]},
            {"id": "people", "component": "List", "children": {"path": "/people", "componentId": "p_card"}},
            b.card("p_card", "p_body"),
            b.column("p_body", ["p_head", "p_note", "p_grants"]),
            b.text("p_head", b.path("head")),
            b.text("p_note", b.path("note"), variant="caption"),
            {"id": "p_grants", "component": "List", "children": {"path": "grants", "componentId": "g_row"}},
            b.column("g_row", ["g_top", "g_why", "g_btns"]),
            b.row("g_top", ["g_label", "g_state"], align="center", justify="spaceBetween"),
            b.text("g_label", b.path("label")),
            b.status_badge("g_state", b.path("state")),
            b.text("g_why", b.path("why"), variant="caption"),
            b.row("g_btns", ["g_ctrl", "g_rev", "g_keep"], justify="end"),
            *b.labelled_button("g_ctrl", "Keep with control", "keep_control", variant="borderless",
                               context={"user": b.path("user"), "ent": b.path("ent")}, user_message="Kept with a control"),
            *b.labelled_button("g_rev", "Revoke", "revoke", variant="borderless",
                               context={"user": b.path("user"), "ent": b.path("ent")}, user_message="Revoked access"),
            *b.labelled_button("g_keep", "Keep", "keep", context={"user": b.path("user"), "ent": b.path("ent")},
                               user_message="Kept access"),
            b.data_table("conflicts", [{"key": "who", "label": "Person"}, {"key": "pair", "label": "Access pair"},
                                       {"key": "risk", "label": "Risk"}, {"key": "state", "label": "State"}],
                         b.path("/conflicts")),
            b.data_table("tickets", [{"key": "ticket", "label": "Ticket (draft)"}, {"key": "who", "label": "Person"},
                                     {"key": "access", "label": "Remove"}], b.path("/tickets")),
            b.text("summary", b.path("/summary")),
            b.row("actions", ["a_note", "a_accept", "a_cert"], align="center", justify="end"),
            b.text("a_note", "Tickets and the summary are drafts; nothing is sent.", variant="caption"),
            *b.labelled_button("a_accept", "Accept recommendations", "accept_all", variant="borderless",
                               user_message="Accepted the recommendations"),
            *b.labelled_button("a_cert", "Certify review", "certify", variant="primary", user_message="Certified"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        us = st["users"]
        recs = [recommend(u, g)[0] for u in us for g in u.grants]
        return Turn(reply=f"{len(us)} people, {len(recs)} access items. I suggest revoking {recs.count('revoke')} "
                          f"(a leaver, a mover, unused access and conflicts), keeping {recs.count('keep')}, and "
                          f"{recs.count('review')} {'is' if recs.count('review') == 1 else 'are'} your call.",
                    messages=msgs)

    def _decide(self, session: Session, uid: str, ent: str, decision: str) -> Turn:
        st = session.state
        u = next((x for x in st["users"] if x.id == uid), None)
        if u is None:
            return Turn(reply="That person isn't in this review.")
        refusal = decide(u, ent, decision)
        if refusal:
            return Turn(reply=refusal)
        g = next(x for x in u.grants if x.ent == ent)
        rec = recommend(u, g)[0]
        against = (decision == "keep" and rec == "revoke") or (decision == "revoke" and rec == "keep")
        reply = f"{u.name}: {ent_label(ent)}, {DECIDED[decision].split(' ', 1)[1].lower()}."
        if decision == "keep_control":
            reply += f" Control recorded: {g.control}."
        if against:
            reply += " That's against the recommendation, so it's marked for the auditor."
            st.setdefault("overrides", set()).add((uid, ent))
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _accept(self, session: Session) -> Turn:
        st = session.state
        n = 0
        for u in st["users"]:
            for g in u.grants:
                rec = recommend(u, g)[0]
                if not g.decision and rec == "revoke":
                    decide(u, g.ent, "revoke")
                    n += 1
        for u in st["users"]:  # keeps after revokes, so conflicts that a revoke resolved don't block them
            for g in u.grants:
                if not g.decision and recommend(u, g)[0] == "keep" and not decide(u, g.ent, "keep"):
                    n += 1
        left = [f"{u.name}: {ent_label(g.ent)}" for u in st["users"] for g in u.grants if not g.decision]
        return Turn(reply=f"Applied {n} recommendations. " + (f"Still yours to decide: {'; '.join(left)}." if left else
                                                              "Nothing left to decide."),
                    messages=[b.update_data_model(st["sid"], self._data(st))])

    def _certify(self, session: Session, llm: LLM) -> Turn:
        st = session.state
        problems = can_certify(st["users"])
        if problems:
            return Turn(reply="Not yet: " + " ".join(problems))
        f = facts(st["users"])
        if llm.is_mock:
            summary, source = rule_summary(f), "rules"
        else:
            summary, source = llm_summary(llm, f)
        overrides = st.get("overrides") or set()
        if overrides:
            summary += f" {len(overrides)} decision{'s' if len(overrides) > 1 else ''} went against the recommendation."
        n = 0
        tickets = []
        for u in st["users"]:
            for g in u.grants:
                if g.decision == "revoke":
                    n += 1
                    tickets.append({"ticket": f"IAM-{8800 + n}", "who": u.name, "access": ent_label(g.ent)})
        st.update({"certified": f"{f['certified_on']}", "tickets": tickets, "summary": summary})
        return Turn(reply=f"Certified. {len(tickets)} revocation tickets drafted for IT, and the audit summary is "
                          f"written ({source}). Nothing is sent from here.",
                    messages=[b.update_data_model(st["sid"], self._data(st))], notes=[f"Summary source: {source}"])
