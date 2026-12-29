"""Quarterly roadmap planner: signals grouped into a backlog, scored, and fitted to team capacity.

    "Plan next quarter" ─► surface with KPI tiles, capacity per team, the plan by team,
         what's out and why, raw signals per item, and a stakeholder update draft
    Pin / Defer buttons, or plain words ("we must ship SSO for Northwind", "Mobile loses an
         engineer", "weigh revenue more") ─► re-plan; the Changes tab says what came in and
         what got bumped, and why
    Approve plan ─► the plan is locked and the update draft is final (nothing is sent)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from a2ui_kit import guard
from intake import EXAMPLE, hold, llm_change, rule_change
from roadmap import BACKLOG, BY_ID, QUARTER, SIGNALS, TEAMS, Settings, diff, plan, score


class RoadmapPlannerAgent:
    title = "Roadmap planner agent (A2UI)"
    greeting = (f"I turn customer signals into a {QUARTER} roadmap that fits your teams. Say *\"Plan next quarter\"*. "
                "Then pin or defer items, or tell me what changed (\"Mobile loses an engineer\").")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if action:
            act = action["action"]
            if act.get("surfaceId") != st.get("sid"):
                return Turn(reply="That roadmap screen is out of date.")
            name, ctx = act.get("name"), act.get("context") or {}
            if name == "approve":
                return self._approve(session)
            if name == "reopen":
                return self._reopen(session)
            if name in ("pin", "drop", "restore", "unpin"):
                return self._apply(session, name, str(ctx.get("id") or ""), "", 0, "")
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        t = text.lower()
        if "settings" not in st or any(w in t for w in ("plan next quarter", "start over", "new plan", "plan the quarter")):
            if "settings" not in st and not any(w in t for w in ("plan", "roadmap", "quarter", "prioriti")):
                return Turn(reply="Say \"Plan next quarter\" and I'll build the roadmap from this quarter's signals.")
            return self._start(session)
        if t in ("approve", "approve the plan", "lock it"):
            return self._approve(session)
        if t in ("reopen", "unlock"):
            return self._reopen(session)
        notes: list[str] = []
        if llm.is_mock:
            c = rule_change(text)
        else:
            try:
                c = llm_change(llm, text)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                c = rule_change(text)
        if c.action and (h := hold(text)):
            return Turn(reply=guard.question(h, EXAMPLE), notes=notes)
        if c.ambiguous:
            return Turn(reply="That could mean " + " or ".join(BY_ID[i].title for i in c.ambiguous) + ". Which one?",
                        notes=notes)
        if not c.action:
            return Turn(reply="I can pin or defer an item, change a team's engineers (\"Web gains one engineer\"), or "
                              "weigh revenue more. Or use the buttons on the plan.", notes=notes)
        turn = self._apply(session, c.action, c.item, c.team, c.delta, c.mode)
        turn.notes = notes + turn.notes
        return turn

    # ------------------------------------------------------------ state
    def _data(self, st: dict) -> dict:
        s: Settings = st["settings"]
        p = st["plan"]
        inc = [BY_ID[i] for i in p.included]
        total_arr = sum(i.arr for i in BACKLOG)
        evidence = {i.tag: [x for x in SIGNALS if x[2] == i.tag] for i in BACKLOG}
        accounts = {x[1] for i in inc for x in evidence[i.tag]}

        def card(i, out=False):
            ev = evidence[i.tag]
            head = (f"**{i.title}** · {i.team} · {i.effort} wks · score {score(i, s.mode)}"
                    + (" · pinned" if i.id in s.pinned else ""))
            detail = (f"{i.reach} accounts, ₹{i.arr} lakh ARR asking · {len(ev)} signal{'s' if len(ev) != 1 else ''}"
                      + (f" · needs {', '.join(BY_ID[d].title for d in i.depends)}" if i.depends else ""))
            if out:
                detail = f"{p.reasons.get(i.id, '')}. " + detail
            return {"id": i.id, "head": head, "detail": detail}

        status = "Approved" if st["approved"] else "Draft"
        return {
            "status": status,
            "kpi": {"items": f"{len(inc)} of {len(BACKLOG)}",
                    "arr": f"₹{sum(i.arr for i in inc):,} L of {total_arr:,} L",
                    "accounts": str(len(accounts)),
                    "capacity": f"{sum(p.used.values()):g} of {sum(s.capacity(t) for t in TEAMS):g} wks"},
            "mode": ("Scored by RICE weighted by the ARR of the accounts asking" if s.mode == "revenue" else
                     "Scored by RICE: reach × impact × confidence ÷ effort"),
            "problems": " ".join(p.problems),
            "capacity": [{"team": t, "engineers": str(s.engineers[t]), "capacity": f"{s.capacity(t):g}",
                          "used": f"{p.used[t]:g}", "left": f"{s.capacity(t) - p.used[t]:g}"} for t in TEAMS],
            "plan": [card(i) for i in sorted(inc, key=lambda i: (list(TEAMS).index(i.team), -score(i, s.mode)))],
            "out": [card(BY_ID[i], out=True) for i in sorted(p.reasons, key=lambda i: -score(BY_ID[i], s.mode))]
                   or [{"id": "", "head": "Everything fits.", "detail": ""}],
            "changes": [{"line": x} for x in st["log"]] or [{"line": "No changes yet."}],
            "signals": [{"line": f"**{i.title}** · {len(evidence[i.tag])} · " + "; ".join(f"{x[1]} ({x[0]}): \"{x[3]}\""
                                                                                     for x in evidence[i.tag][:3])}
                        for i in sorted(BACKLOG, key=lambda i: -len(evidence[i.tag]))],
            "update": self._update(st),
        }

    def _update(self, st: dict) -> str:
        s, p = st["settings"], st["plan"]
        head = (f"**{QUARTER} roadmap: {'approved' if st['approved'] else 'draft'}** (for the leadership and sales "
                "update; not sent)")
        by_team = []
        for t in TEAMS:
            items = [BY_ID[i].title for i in p.included if BY_ID[i].team == t]
            by_team.append(f"- **{t}** ({p.used[t]:g} of {s.capacity(t):g} weeks): " + (", ".join(items) or "nothing new"))
        out = [f"- {BY_ID[i].title}: {p.reasons[i][0].lower() + p.reasons[i][1:]}" for i in list(p.reasons)[:5]]
        return "\n\n".join([head, "\n".join(by_team), "Not this quarter:\n" + "\n".join(out),
                            "Capacity assumes 70% focus time; the rest goes to bugs, support and on-call."])

    def _replan(self, st: dict, what: str) -> list[str]:
        before = st["plan"]
        st["plan"] = plan(st["settings"])
        d = diff(before, st["plan"])
        st["log"][:0] = [f"**{what}**"] + [f"- {x}" for x in d] + ([] if d else ["- The plan didn't change."])
        return d

    # ------------------------------------------------------------ actions
    def _start(self, session: Session) -> Turn:
        st = session.state
        st.update(settings=Settings(), plan=None, log=[], approved=False)
        st["plan"] = plan(st["settings"])
        old, sid = st.get("sid"), session.new_surface_id("roadmap")
        st["sid"] = sid
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "mode", "kpis", "problems", "cap", "controls", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {QUARTER} roadmap · field-service app"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("mode", b.path("/mode"), variant="caption"),
            b.row("kpis", ["k_items", "k_arr", "k_acc", "k_cap"]),
            b.kpi_tile("k_items", "Items in plan", b.path("/kpi/items")),
            b.kpi_tile("k_arr", "ARR asking, covered", b.path("/kpi/arr")),
            b.kpi_tile("k_acc", "Accounts who asked, served", b.path("/kpi/accounts")),
            b.kpi_tile("k_cap", "Capacity used", b.path("/kpi/capacity")),
            b.text("problems", b.path("/problems")),
            b.data_table("cap", [{"key": "team", "label": "Team"}, {"key": "engineers", "label": "Engineers"},
                                 {"key": "capacity", "label": "Weeks available"}, {"key": "used", "label": "Planned"},
                                 {"key": "left", "label": "Left"}], b.path("/capacity")),
            b.row("controls", ["c_help", "c_reopen", "c_approve"], align="center", justify="end"),
            b.text("c_help", "Pin what must ship, defer what can wait, or tell me what changed.", variant="caption"),
            *b.labelled_button("c_reopen", "Reopen", "reopen", variant="borderless"),
            *b.labelled_button("c_approve", "Approve plan", "approve", variant="primary"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Plan", "child": "plan"}, {"title": "Not this quarter", "child": "out"},
                {"title": "Changes", "child": "chg"}, {"title": "Signals", "child": "sig"},
                {"title": "Update draft", "child": "upd"}]},
            {"id": "plan", "component": "List", "children": {"path": "/plan", "componentId": "p_card"}},
            b.card("p_card", "p_body"),
            b.row("p_body", ["p_text", "p_btn"], align="center"),
            b.column("p_text", ["p_head", "p_detail"]),
            b.text("p_head", b.path("head")),
            b.text("p_detail", b.path("detail"), variant="caption"),
            *b.labelled_button("p_btn", "Defer", "drop", context={"id": b.path("id")}, variant="borderless"),
            {"id": "out", "component": "List", "children": {"path": "/out", "componentId": "o_card"}},
            b.card("o_card", "o_body"),
            b.row("o_body", ["o_text", "o_btn"], align="center"),
            b.column("o_text", ["o_head", "o_detail"]),
            b.text("o_head", b.path("head")),
            b.text("o_detail", b.path("detail"), variant="caption"),
            *b.labelled_button("o_btn", "Pin", "pin", context={"id": b.path("id")}),
            {"id": "chg", "component": "List", "children": {"path": "/changes", "componentId": "chg_row"}},
            b.text("chg_row", b.path("line")),
            {"id": "sig", "component": "List", "children": {"path": "/signals", "componentId": "sig_row"}},
            b.text("sig_row", b.path("line")),
            b.text("upd", b.path("/update")),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        p = st["plan"]
        top = [BY_ID[i].title for i in p.included[:3]]
        return Turn(reply=f"{len(SIGNALS)} signals grouped into {len(BACKLOG)} items. {len(p.included)} fit this quarter; "
                          f"top of the list: {', '.join(top)}. {len(p.reasons)} don't fit, each with the reason.",
                    messages=msgs)

    def _apply(self, session: Session, action: str, item: str, team: str, delta: int, mode: str) -> Turn:
        st = session.state
        if st.get("approved"):
            return Turn(reply="The plan is approved. Press Reopen (or say \"reopen\") to change it.")
        s: Settings = st["settings"]
        if action in ("pin", "drop", "restore", "unpin") and item not in BY_ID:
            return Turn(reply="I couldn't find that item.")
        title = BY_ID[item].title if item else ""
        if action == "pin":
            s.pinned = [*([x for x in s.pinned if x != item]), item]
            s.dropped = [x for x in s.dropped if x != item]
            what = f"Pinned {title}"
        elif action == "drop":
            s.dropped = [*s.dropped, item] if item not in s.dropped else s.dropped
            s.pinned = [x for x in s.pinned if x != item]
            what = f"Deferred {title}"
        elif action == "unpin":
            s.pinned = [x for x in s.pinned if x != item]
            what = f"Unpinned {title}"
        elif action == "restore":
            s.dropped = [x for x in s.dropped if x != item]
            what = f"Brought back {title}"
        elif action == "capacity":
            new = s.engineers[team] + delta
            if new < 1:
                return Turn(reply=f"{team} can't go below one engineer.")
            s.engineers[team] = new
            what = f"{team} {'gains' if delta > 0 else 'loses'} {abs(delta)} engineer{'s' if abs(delta) != 1 else ''} (now {new})"
        else:
            s.mode = mode
            what = "Weighing by revenue" if mode == "revenue" else "Back to plain RICE"
        d = self._replan(st, what)
        p = st["plan"]
        reply = f"{what}. " + ("; ".join(d) + "." if d else "The plan didn't change.")
        if p.problems:
            reply += " ⚠ " + " ".join(p.problems)
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _approve(self, session: Session) -> Turn:
        st = session.state
        if "plan" not in st:
            return Turn(reply="There's no plan yet.")
        if st["plan"].problems:
            return Turn(reply="A pinned item doesn't fit. Free up capacity or unpin it before approving.")
        st["approved"] = True
        st["log"].insert(0, "**Plan approved**")
        return Turn(reply="Approved. The update draft is final; nothing has been sent.",
                    messages=[b.update_data_model(st["sid"], self._data(st))])

    def _reopen(self, session: Session) -> Turn:
        st = session.state
        if not st.get("approved"):
            return Turn(reply="The plan is still a draft.")
        st["approved"] = False
        st["log"].insert(0, "**Reopened**")
        return Turn(reply="Reopened. Changes are allowed again.", messages=[b.update_data_model(st["sid"], self._data(st))])
