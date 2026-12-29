"""Privacy request desk: a data subject request turned into a plan a privacy team can approve.

    "Open R-1042" ─► the deadline, identity, every system searched, each record with what happens
         to it and why, the redactions (other people's names, emails and phone numbers), and a
         response draft (not sent)
    Deletion requests ─► delete where allowed; keep what tax law or an open dispute requires, with
         the reason; marketing goes on a suppression list; approval needs a typed confirmation
    A request from an address that isn't on the account ─► nothing is released until identity is
         confirmed; a verification email to the account address is drafted instead
Demo only: nothing is deleted or sent.
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit import guard
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import EXAMPLE, hold, llm_ask, rule_ask
from privacy import REQUESTS, SYSTEMS, TODAY, plan, redact


def confirm_word(rid: str) -> str:
    return f"DELETE {rid}"


class PrivacyRequestAgent:
    title = "Privacy request desk (data subject requests, A2UI)"
    greeting = ("I prepare data subject requests for the privacy team: the deadline, identity, what we hold in each "
                "system and what happens to it, with redactions and a response draft. Try *\"What's due?\"*, "
                "*\"Open Priya's access request\"* or *\"Open the deletion request\"*. Nothing is deleted or sent.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("cases", {})
        if action:
            act = action["action"]
            name, ctx = act.get("name"), act.get("context") or {}
            if name == "open":
                return self._open(session, str(ctx.get("id", "")))
            if act.get("surfaceId") != st.get("sid"):
                return Turn(reply="That screen is out of date; open the request again.")
            fn = {"verify": self._verify, "reviewed": self._reviewed,
                  "approve": lambda s: self._approve(s, str(ctx.get("confirm") or ""))}.get(name)
            return fn(session) if fn else Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        notes: list[str] = []
        if llm.is_mock:
            ask = rule_ask(text)
        else:
            try:
                ask = llm_ask(llm, text)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                ask = rule_ask(text)
        if ask.intent and (h := hold(text)):
            return Turn(reply=guard.question(h, EXAMPLE, "I haven't opened anything"), notes=notes)
        if ask.intent == "open":
            turn = self._open(session, ask.request)
            turn.notes = notes
            return turn
        if ask.intent == "list":
            return Turn(reply=self._queue(), notes=notes)
        return Turn(reply="I can open a request (\"Open R-1042\", \"Open the deletion request\") or show what's due.",
                    notes=notes)

    # ------------------------------------------------------------ state
    def _case(self, session: Session, rid: str) -> dict:
        r = REQUESTS[rid]
        return session.state["cases"].setdefault(rid, {"verified": r.address_matches, "reviewed": False, "approved": False})

    def _status(self, rid: str, c: dict) -> tuple[str, str]:
        r = REQUESTS[rid]
        if c["approved"]:
            return "Approved: drafts ready, nothing sent", "positive"
        if not c["verified"]:
            return "Waiting on identity", "attention"
        if r.kind == "access" and self._redactions(rid) and not c["reviewed"]:
            return "Review redactions", "attention"
        return "Ready to approve", "neutral"

    def _redactions(self, rid: str) -> list[dict]:
        r = REQUESTS[rid]
        out = []
        for rec in r.records:
            after, found = redact(rec.text, r)
            if found:
                out.append({"system": f"{rec.system}: {rec.summary}", "before": rec.text, "after": after,
                            "what": ", ".join(dict.fromkeys(found))})
        return out

    def _queue(self) -> str:
        rows = sorted(REQUESTS.values(), key=lambda r: r.due)
        lines = [f"- **{r.id}** {r.kind} request from {r.name}: due {r.due:%d %b} ({r.days_left} days left)"
                 + ("" if r.address_matches else "; sent from an address that isn't on the account") for r in rows]
        return "Open requests, nearest deadline first:\n" + "\n".join(lines)

    # ------------------------------------------------------------ actions
    def _verify(self, session: Session) -> Turn:
        st = session.state
        rid, r = st["rid"], REQUESTS[st["rid"]]
        c = self._case(session, rid)
        if c["verified"]:
            return Turn(reply="Identity is already confirmed for this request.")
        c["verified"] = True
        return Turn(reply=f"Recorded: {r.name} confirmed the code sent to the account address ({r.account_email}). "
                          "That's the reviewer's word on the record; the screen now treats the request as verified.",
                    messages=[b.update_data_model(st["sid"], self._data(rid, c))])

    def _reviewed(self, session: Session) -> Turn:
        st = session.state
        rid = st["rid"]
        c = self._case(session, rid)
        if not self._redactions(rid):
            return Turn(reply="There's nothing to redact in this request.")
        c["reviewed"] = True
        return Turn(reply="Redactions marked as reviewed.", messages=[b.update_data_model(st["sid"], self._data(rid, c))])

    def _approve(self, session: Session, confirm: str) -> Turn:
        st = session.state
        rid, r = st["rid"], REQUESTS[st["rid"]]
        c = self._case(session, rid)
        if c["approved"]:
            return Turn(reply="This request is already approved.")
        if not c["verified"]:
            return Turn(reply="Not yet: identity isn't confirmed, so nothing can be released or deleted. Send the "
                              "verification email first (it's drafted in the Response tab).")
        if r.kind == "access" and self._redactions(rid) and not c["reviewed"]:
            return Turn(reply="Not yet: review the redactions first, so no one else's details go out.")
        if r.kind == "deletion" and confirm.strip() != confirm_word(rid):
            return Turn(reply=f"Type **{confirm_word(rid)}** to approve a deletion plan.")
        c["approved"] = True
        what = ("the deletion plan and the reply" if r.kind == "deletion" else "the response pack")
        return Turn(reply=f"Approved {what} for {rid}. Nothing has been deleted or sent: this is a demo, and in a real "
                          "setup each system's owner would carry out their line of the plan.",
                    messages=[b.update_data_model(st["sid"], self._data(rid, c))])

    # ------------------------------------------------------------ screen
    def _data(self, rid: str, c: dict) -> dict:
        r = REQUESTS[rid]
        rows = plan(r)
        status, _ = self._status(rid, c)
        reds = self._redactions(rid)
        found_systems = sorted({rec.system for rec in r.records}, key=SYSTEMS.index)
        kept = [x for x in rows if x["action"].startswith(("Keep", "Let expire"))]
        if r.kind == "access":
            k3 = ("Redactions", f"{len(reds)} records", "other people's details")
        else:
            k3 = ("Delete / keep", f"{len(rows) - len(kept)} / {len(kept)}", "kept records have a reason")
        checks = [
            f"**Deadline:** received {r.received:%d %b}, due {r.due:%d %b %Y} ({r.days_left} days left on "
            f"{TODAY:%d %b}); an extension is a separate decision with a letter to the person",
            ("**Identity:** request came from the account's own address" if r.address_matches else
             f"**Identity:** request came from {r.sent_from}, but the account address is {r.account_email}. "
             + ("Confirmed by a code sent to the account address (reviewer's word)." if c["verified"]
                else "**Nothing is released until it's confirmed.**")),
            f"**Systems searched:** {len(SYSTEMS)} of {len(SYSTEMS)}; found data in {len(found_systems)} "
            f"({', '.join(found_systems)})",
        ]
        if r.kind == "access":
            checks.append("**Other people:** names, emails and phone numbers that aren't the requester's are removed "
                          "from free text before release")
        else:
            holds = [rec for rec in r.records if rec.legal_hold]
            checks.append("**Legal hold:** " + ("; ".join(h.legal_hold for h in holds) + " (kept until it closes)"
                                                 if holds else "none"))
            checks.append("**Retention:** records the law requires us to keep are restricted, not deleted, and the "
                          "person is told why")
        return {
            "status": status, "confirm": "",
            "kpi": {"due": f"{r.due:%d %b}", "left": f"{r.days_left} days left", "systems": f"{len(found_systems)} of {len(SYSTEMS)}",
                    "records": str(len(rows)), "k3_value": k3[1], "k3_note": k3[2]},
            "plan": rows,
            "redactions": reds or [{"system": "Nothing to redact", "before": "", "after": "", "what": ""}],
            "checks": [{"line": x} for x in checks],
            "draft": self._draft(r, c, rows, kept),
        }

    def _draft(self, r, c, rows, kept) -> str:
        first = r.name.split()[0]
        if not c["verified"]:
            return (f"**To:** {r.account_email} (the address on the account, not {r.sent_from}) · draft, not sent\n\n"
                    f"Hi {first},\n\nWe received a request for a copy of your data from {r.sent_from}, which isn't the "
                    "address on your account. To protect your data, please confirm it was you by replying to this email "
                    "with the code we've sent to this address. We'll send your data once you've confirmed.\n\nPrivacy team")
        if r.kind == "access":
            systems = sorted({x["system"] for x in rows}, key=SYSTEMS.index)
            return (f"**To:** {r.account_email} · draft, not sent\n\nHi {first},\n\nAttached is a copy of the personal "
                    f"data we hold about you, from {len(systems)} systems: {', '.join(systems)}. Where a support note "
                    "mentions other people, their details have been removed. You can ask us to correct or delete any of "
                    "it.\n\nPrivacy team")
        deleted = [x["system"] for x in rows if not x["action"].startswith(("Keep", "Let expire"))]
        said = {"Keep (legal hold)": "kept while the open dispute it relates to is settled, then deleted",
                "Keep, restrict use": "kept because the law requires it, and used for nothing else",
                "Let expire": "deleted automatically within 90 days of the call"}
        keep_lines = "\n".join(f"- {x['system']}: {said[x['action']]}" for x in kept)
        return (f"**To:** {r.account_email} · draft, not sent\n\nHi {first},\n\nWe've deleted your data from: "
                f"{', '.join(dict.fromkeys(deleted))}. Your email address stays on a suppression list so you aren't "
                f"emailed again. We have to keep some records for now:\n{keep_lines}\n\nPrivacy team")

    def _open(self, session: Session, rid: str) -> Turn:
        st = session.state
        if rid not in REQUESTS:
            return Turn(reply="I don't have that request.")
        r = REQUESTS[rid]
        c = self._case(session, rid)
        old, sid = st.get("sid"), session.new_surface_id("dsr")
        st.update(sid=sid, rid=rid)
        _, tone = self._status(rid, c)
        others = [k for k in REQUESTS if k != rid]
        actions = ["btn_verify"] if not r.address_matches else []
        actions += ["btn_reviewed"] if r.kind == "access" and self._redactions(rid) else []
        approve_ctx = {"confirm": b.path("/confirm")} if r.kind == "deletion" else {}
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "acts", "tabs", "pick"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {rid} · {r.kind} request from {r.name}"),
            b.status_badge("badge", b.path("/status"), tone=tone),
            b.text("sub", f"Received {r.received:%d %b} from {r.sent_from}. Demo: nothing is deleted or sent.", variant="caption"),
            b.row("kpis", ["k_due", "k_sys", "k_rec", "k_3"]),
            b.kpi_tile("k_due", "Due", b.path("/kpi/due"), b.path("/kpi/left")),
            b.kpi_tile("k_sys", "Systems with data", b.path("/kpi/systems")),
            b.kpi_tile("k_rec", "Records", b.path("/kpi/records")),
            b.kpi_tile("k_3", "Redactions" if r.kind == "access" else "Delete / keep", b.path("/kpi/k3_value"), b.path("/kpi/k3_note")),
            b.row("acts", [*actions, *(["confirm_field"] if r.kind == "deletion" else []), "btn_approve"], align="end"),
            *(b.labelled_button("btn_verify", "Record identity confirmed", "verify", variant="borderless")
              if "btn_verify" in actions else []),
            *(b.labelled_button("btn_reviewed", "Mark redactions reviewed", "reviewed", variant="borderless")
              if "btn_reviewed" in actions else []),
            *([b.text_field("confirm_field", "Type to approve", "/confirm", placeholder=confirm_word(rid))]
              if r.kind == "deletion" else []),
            *b.labelled_button("btn_approve", "Approve deletion plan" if r.kind == "deletion" else "Approve response pack",
                               "approve", context=approve_ctx, variant="primary"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Records and plan", "child": "plan"}, {"title": "Redactions", "child": "reds"},
                {"title": "Checks", "child": "checks"}, {"title": "Response draft", "child": "draft"}]},
            b.data_table("plan", [{"key": "system", "label": "System"}, {"key": "record", "label": "Record"},
                                  {"key": "when", "label": "When"}, {"key": "action", "label": "What happens"},
                                  {"key": "why", "label": "Why"}], b.path("/plan")),
            b.data_table("reds", [{"key": "system", "label": "Record"}, {"key": "what", "label": "Removed"},
                                  {"key": "after", "label": "As released"}], b.path("/redactions")),
            {"id": "checks", "component": "List", "children": {"path": "/checks", "componentId": "chk"}},
            b.text("chk", b.path("line")),
            b.text("draft", b.path("/draft")),
            b.row("pick", ["pick_label", *[f"open_{k.replace('-', '_')}" for k in others]], align="center"),
            b.text("pick_label", "Other requests:", variant="caption"),
            *[x for k in others for x in b.labelled_button(f"open_{k.replace('-', '_')}", f"{k} ({REQUESTS[k].name})", "open",
                                                          context={"id": k}, variant="borderless")],
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(rid, c))]
        status, _ = self._status(rid, c)
        lead = {"Waiting on identity": f"It came from {r.sent_from}, not the account address, so nothing is released "
                                       "until identity is confirmed; the verification email is drafted.",
                "Review redactions": f"{len(self._redactions(rid))} support notes mention other people; review the "
                                     "redactions, then approve.",
                "Ready to approve": "Each record has its action and reason; approve when you're happy."}.get(status, "")
        return Turn(reply=f"**{rid}**, {r.kind} request from {r.name}, due {r.due:%d %b} ({r.days_left} days left). {lead}",
                    messages=msgs)
