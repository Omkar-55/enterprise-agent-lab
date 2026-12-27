"""Employee service desk: one request, several people, live surfaces.

    employee message ─► request form (type-specific, pre-filled)
        submit ─► tracker surface for that request (approval chain, timeline)
    approver inbox ─► cards waiting for the selected approver
        approve / reject ─► updateDataModel on the inbox AND on the employee's
                            tracker, which is still on screen

Approval chains, segregation of duties and leave balances come from
`directory.py`. The model only classifies the message and extracts details.
"""

from __future__ import annotations

from datetime import date, datetime

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from directory import APPS, HARDWARE, LEAVE_BALANCE, LEAVE_TYPES, PEOPLE, REQUESTER, route, validate
from intake import Intake, llm_intake, rule_intake

STATE_LABEL = {"approved": "✅ Approved", "waiting": "⏳ Waiting", "pending": "○ Not started", "rejected": "❌ Rejected"}
KIND_LABEL = {"access": "App access", "hardware": "Hardware", "leave": "Leave"}
APPROVERS = ["arjun", "kavya", "rohan", "nisha", "priya"]


def now() -> str:
    return datetime.now().strftime("%d %b, %H:%M")


class ServiceRequestAgent:
    title = "Service request agent (A2UI)"
    greeting = (
        "Hi Priya. Tell me what you need from IT or HR, for example *\"I need Salesforce pipeline editor access for "
        "the Q1 forecast review\"*, *\"my laptop battery is swelling\"* or *\"5 days earned leave from 12 Jan\"*. "
        "Say *\"approver inbox\"* to see it from the approvers' side."
    )

    def __init__(self, today: date | None = None) -> None:
        self.today = today or date.today()

    # ------------------------------------------------------------------ entry
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("requests", {})
        st.setdefault("live", set())
        st.setdefault("balance", dict(LEAVE_BALANCE))
        if action:
            return self._on_action(session, action["action"])
        text = message or ""
        if "inbox" in text.lower() or "approver" in text.lower():
            return self._inbox(session, st.get("actor", "arjun"), "Here's the approver inbox.")
        notes: list[str] = []
        if llm.is_mock:
            intake = rule_intake(text, self.today)
        else:
            try:
                intake = llm_intake(llm, text, self.today)
            except LLMError as exc:
                notes.append(f"LLM intake failed, used rules instead: {exc}")
                intake = rule_intake(text, self.today)
        return self._form(session, intake, notes)

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") not in st["live"]:
            return Turn(reply="That card is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        if name == "submit_request":
            return self._submit(session, act["surfaceId"], ctx.get("form") or {})
        if name == "open_inbox":
            return self._inbox(session, st.get("actor", "arjun"), "Here's the approver inbox.")
        if name == "switch_actor":
            actor = _first(ctx.get("actor"))
            if actor not in PEOPLE:
                return Turn(reply="Pick who you're acting as.")
            st["actor"] = actor
            return Turn(reply=f"Now acting as {PEOPLE[actor]['name']}.",
                        messages=[b.update_data_model(st["inbox"], self._inbox_data(session, actor))])
        if name in {"approve", "reject"}:
            return self._decide(session, name, ctx)
        if name == "withdraw":
            req = st["requests"].get(str(ctx.get("request_id")))
            if not req or req["status"] != "In approval":
                return Turn(reply="Only a request still in approval can be withdrawn.")
            req["status"] = "Withdrawn"
            req["timeline"].insert(0, {"at": now(), "what": "Withdrawn by Priya Sharma"})
            return Turn(reply=f"{req['id']} withdrawn.", messages=self._refresh(session, req))
        return Turn(reply=f"I don't know how to handle '{name}'.")

    # ------------------------------------------------------------- request
    def _form(self, session: Session, intake: Intake, notes: list[str]) -> Turn:
        st = session.state
        sid = session.new_surface_id("form")
        old = st.get("form")
        st["form"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        d = intake.details
        k = intake.kind
        fields: list[dict] = []
        data: dict = {"kind": k, "reason": d.get("reason", "")}
        if k == "access":
            app = d.get("app", "")
            roles = APPS[app]["roles"] if app else sorted({r for a in APPS.values() for r in a["roles"]})
            data.update(app=[app] if app else [], role=[d["role"]] if d.get("role") else [])
            fields += [
                b.choice("f_app", "Application", "/form/app", [(key, a["label"]) for key, a in APPS.items()],
                         checks=[b.required_check("/form/app", "Pick an application.")]),
                b.choice("f_role", "Role", "/form/role", [(r, r) for r in roles], chips=True,
                         checks=[b.required_check("/form/role", "Pick a role.")]),
                b.text_field("f_reason", "Business reason", "/form/reason", variant="longText",
                             checks=[{"condition": b.call("length", value=b.path("/form/reason"), min=15),
                                      "message": "At least 15 characters."}]),
            ]
        elif k == "hardware":
            data.update(item=[d["item"]] if d.get("item") else [])
            fields += [
                b.choice("f_item", "Item", "/form/item",
                         [(key, f"{h['label']} · ₹{h['cost']:,}") for key, h in HARDWARE.items()],
                         checks=[b.required_check("/form/item", "Pick an item.")]),
                b.text_field("f_reason", "What's wrong, or why you need it", "/form/reason", variant="longText",
                             checks=[{"condition": b.call("length", value=b.path("/form/reason"), min=10),
                                      "message": "At least 10 characters."}]),
            ]
        else:
            bal = st["balance"]
            data.update(leave_type=[d["leave_type"]] if d.get("leave_type") else [], start=d.get("start", ""),
                        days=d.get("days", ""))
            fields += [
                b.choice("f_type", "Leave type", "/form/leave_type",
                         [(key, f"{v} ({bal[key]} days left)") for key, v in LEAVE_TYPES.items()], chips=True,
                         checks=[b.required_check("/form/leave_type", "Pick a leave type.")]),
                b.row("f_dates", ["f_start", "f_days"]),
                b.date_input("f_start", "First day", "/form/start",
                             checks=[b.required_check("/form/start", "Pick a start date.")]),
                b.text_field("f_days", "Working days", "/form/days", variant="number",
                             checks=[b.numeric_check("/form/days", "Between 1 and 30 days.", min=1, max=30)]),
                b.text_field("f_reason", "Note for your manager (optional)", "/form/reason", variant="longText"),
            ]
        field_ids = [f["id"] for f in fields if f["id"] not in {"f_start", "f_days"}]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "who", *field_ids, "route_hint", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## New {KIND_LABEL[k].lower()} request"),
            b.status_badge("badge", "Draft"),
            b.text("who", f"Requested by {PEOPLE[REQUESTER]['name']}, {PEOPLE[REQUESTER]['title']} · "
                          f"manager {PEOPLE[PEOPLE[REQUESTER]['manager']]['name']}", variant="caption"),
            *fields,
            b.text("route_hint", "You'll see who needs to approve this as soon as you submit.", variant="caption"),
            b.row("actions", ["submit"], justify="end"),
            *b.labelled_button("submit", "Submit request", "submit_request", variant="primary",
                               context={"form": b.path("/form")}, user_message="Submitted the request"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, {"form": data})]
        got = [x for x in ("app", "role", "item", "leave_type", "start", "days") if d.get(x)]
        reply = (f"I've started your **{KIND_LABEL[k].lower()}** request"
                 + (f" and filled in {len(got)} detail{'s' if len(got) != 1 else ''} from your message." if got else ".")
                 + " Check it and submit.")
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _submit(self, session: Session, form_sid: str, form: dict) -> Turn:
        st = session.state
        k = form.get("kind")
        d = {"app": _first(form.get("app")), "role": _first(form.get("role")), "item": _first(form.get("item")),
             "leave_type": _first(form.get("leave_type")), "start": form.get("start", ""),
             "days": form.get("days", ""), "reason": str(form.get("reason") or "")}
        problems = validate(k, d, st["balance"])
        if problems:
            return Turn(reply="I can't submit that yet. " + " ".join(problems))
        rid = f"REQ-{1000 + len(st['requests']) + 1}"
        steps = route(k, d)
        req = {"id": rid, "kind": k, "details": d, "steps": steps, "status": "In approval",
               "timeline": [{"at": now(), "what": f"Submitted by {PEOPLE[REQUESTER]['name']}"}]}
        st["requests"][rid] = req
        tid = f"track-{rid.lower()}"
        req["tracker"] = tid
        st["live"].discard(form_sid)
        st["live"].add(tid)
        st["form"] = None
        msgs = [b.delete_surface(form_sid), *self._tracker(tid, req)]
        first = steps[0]
        return Turn(reply=f"Submitted as **{rid}**. It needs {len(steps)} approval{'s' if len(steps) > 1 else ''}; "
                          f"{PEOPLE[first.person]['name']} is first. This card updates as people approve.",
                    messages=msgs)

    # ------------------------------------------------------------- tracker
    def _summary(self, req: dict) -> str:
        d = req["details"]
        if req["kind"] == "access":
            return f"{APPS[d['app']]['label']} · {d['role']}"
        if req["kind"] == "hardware":
            h = HARDWARE[d["item"]]
            return f"{h['label']} · ₹{h['cost']:,}"
        return f"{LEAVE_TYPES[d['leave_type']]} · {d['days']} days from {d['start']}"

    def _tracker_data(self, req: dict) -> dict:
        return {
            "status": req["status"],
            "steps": [{"step": s.label(), "state": STATE_LABEL[s.state], "why": s.reason,
                       "comment": s.comment or "–"} for s in req["steps"]],
            "timeline": req["timeline"],
        }

    def _tracker(self, tid: str, req: dict) -> list[dict]:
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "summary", "steps_title", "steps", "tl_title", "timeline", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {req['id']}: {KIND_LABEL[req['kind']]}"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("summary", self._summary(req)),
            b.text("steps_title", "### Approvals"),
            b.data_table("steps", [{"key": "step", "label": "Step"}, {"key": "state", "label": "Status"},
                                   {"key": "why", "label": "Why"}, {"key": "comment", "label": "Comment"}],
                         b.path("/steps")),
            b.text("tl_title", "### Timeline"),
            b.data_table("timeline", [{"key": "at", "label": "When"}, {"key": "what", "label": "What happened"}],
                         b.path("/timeline")),
            b.row("actions", ["withdraw", "inbox"], justify="end"),
            *b.labelled_button("withdraw", "Withdraw", "withdraw", variant="borderless",
                               context={"request_id": req["id"]}, user_message="Withdrew the request"),
            *b.labelled_button("inbox", "Open approver inbox (demo)", "open_inbox", user_message="Opened the approver inbox"),
        ]
        return [b.create_surface(tid, comps, self._tracker_data(req))]

    # --------------------------------------------------------------- inbox
    def _waiting_for(self, session: Session, actor: str) -> list[dict]:
        items = []
        for req in session.state["requests"].values():
            if req["status"] != "In approval":
                continue
            step = next((s for s in req["steps"] if s.state == "waiting"), None)
            if step and step.person == actor:
                items.append({"id": req["id"], "headline": f"**{req['id']}** · {KIND_LABEL[req['kind']]} · "
                                                           f"{PEOPLE[REQUESTER]['name']}",
                              "summary": self._summary(req), "reason": req["details"].get("reason") or "–",
                              "step": f"You approve as {step.role.lower()}: {step.reason}", "comment": ""})
        return items

    def _inbox_data(self, session: Session, actor: str) -> dict:
        items = self._waiting_for(session, actor)
        p = PEOPLE[actor]
        return {"actor": [actor], "items": items,
                "who": f"Acting as **{p['name']}**, {p['title']}",
                "empty": "" if items else "Nothing waiting for this person."}

    def _inbox(self, session: Session, actor: str, reply: str) -> Turn:
        st = session.state
        old = st.get("inbox")
        sid = session.new_surface_id("inbox")
        st["inbox"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "actor_row", "who", "list", "empty"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Approver inbox"),
            b.status_badge("badge", "Demo: switch people to act as them"),
            b.row("actor_row", ["actor", "switch"], align="end"),
            b.choice("actor", "Act as", "/actor", [(pid, PEOPLE[pid]["name"]) for pid in APPROVERS], chips=True),
            *b.labelled_button("switch", "Switch", "switch_actor", context={"actor": b.path("/actor")}),
            b.text("who", b.path("/who"), variant="caption"),
            {"id": "list", "component": "List", "children": {"path": "/items", "componentId": "item"}},
            b.card("item", "item_body"),
            b.column("item_body", ["i_head", "i_summary", "i_reason", "i_step", "i_comment", "i_actions"]),
            b.text("i_head", b.path("headline")),
            b.text("i_summary", b.path("summary")),
            b.text("i_reason", b.fmt("Reason: ${reason}"), variant="caption"),
            b.text("i_step", b.path("step"), variant="caption"),
            # Relative binding inside the template: each card has its own comment box.
            b.text_field("i_comment", "Comment (needed to reject)", "comment", placeholder="Optional for approval"),
            b.row("i_actions", ["reject", "approve"], justify="end"),
            *b.labelled_button("reject", "Reject", "reject", variant="borderless",
                               context={"request_id": b.path("id"), "actor": b.path("/actor/0"),
                                        "comment": b.path("comment")}, user_message="Rejected a request"),
            *b.labelled_button("approve", "Approve", "approve", variant="primary",
                               context={"request_id": b.path("id"), "actor": b.path("/actor/0"),
                                        "comment": b.path("comment")}, user_message="Approved a request"),
            b.text("empty", b.path("/empty"), variant="caption"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._inbox_data(session, actor))]
        return Turn(reply=reply, messages=msgs)

    # -------------------------------------------------------------- decide
    def _decide(self, session: Session, verb: str, ctx: dict) -> Turn:
        st = session.state
        req = st["requests"].get(str(ctx.get("request_id")))
        actor = str(ctx.get("actor") or "")
        comment = str(ctx.get("comment") or "").strip()
        if not req or req["status"] != "In approval":
            return Turn(reply="That request isn't waiting for approval any more.")
        step = next(s for s in req["steps"] if s.state == "waiting")
        if actor == REQUESTER:
            return Turn(reply="Segregation of duties: Priya can't approve her own request.")
        if actor != step.person:
            return Turn(reply=f"This step is waiting for {PEOPLE[step.person]['name']}, not {PEOPLE[actor]['name']}.")
        if verb == "reject" and len(comment) < 5:
            return Turn(reply="Add a short comment so Priya knows why it was rejected.")
        name = PEOPLE[actor]["name"]
        step.comment = comment
        if verb == "reject":
            step.state = "rejected"
            req["status"] = "Rejected"
            req["timeline"].insert(0, {"at": now(), "what": f"Rejected by {name}: {comment}"})
            reply = f"Rejected {req['id']}. Priya's tracker shows your comment."
        else:
            step.state = "approved"
            req["timeline"].insert(0, {"at": now(), "what": f"Approved by {name} ({step.role.lower()})"
                                                          + (f": {comment}" if comment else "")})
            nxt = next((s for s in req["steps"] if s.state == "pending"), None)
            if nxt:
                nxt.state = "waiting"
                reply = f"Approved. {req['id']} now waits for {PEOPLE[nxt.person]['name']} ({nxt.role.lower()})."
            else:
                req["status"] = "Approved"
                req["timeline"].insert(0, {"at": now(), "what": self._fulfil(session, req)})
                reply = f"Approved. {req['id']} is fully approved and fulfilled (demo)."
        return Turn(reply=reply, messages=self._refresh(session, req))

    def _fulfil(self, session: Session, req: dict) -> str:
        d = req["details"]
        if req["kind"] == "access":
            return f"Access granted: {APPS[d['app']]['label']}, {d['role']} (demo: no system changed)"
        if req["kind"] == "hardware":
            return f"Asset order raised: {HARDWARE[d['item']]['label']} (demo)"
        bal = session.state["balance"]
        bal[d["leave_type"]] -= int(float(d["days"]))
        return f"Leave recorded; {bal[d['leave_type']]} days of {LEAVE_TYPES[d['leave_type']].lower()} left"

    def _refresh(self, session: Session, req: dict) -> list[dict]:
        """One decision updates two surfaces: the employee's tracker and the inbox."""
        st = session.state
        msgs = []
        if req.get("tracker") in st["live"]:
            msgs.append(b.update_data_model(req["tracker"], self._tracker_data(req)))
        if st.get("inbox") in st["live"]:
            msgs.append(b.update_data_model(st["inbox"], self._inbox_data(session, st.get("actor", "arjun"))))
        return msgs


def _first(v):
    return (v[0] if v else "") if isinstance(v, list) else (v or "")
