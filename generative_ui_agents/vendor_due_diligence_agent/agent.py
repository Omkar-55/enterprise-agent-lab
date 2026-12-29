"""Vendor due diligence as a long-running agent: evidence arrives as it is found.

    "Run due diligence on Kestrel Analytics" ─► surface opens and the run streams:
         ten checks, three at a time, each piece of evidence lands with its source,
         the check list, risk score and recommendation update in place
    A possible sanctions match ─► a card for a person (the run carries on, the verdict waits):
         "Not the same person" needs a note; "Confirm match" means reject
    "SOC 2 Type II report received" ─► the finding is resolved (recorded as the reviewer's word,
         applied later if that check hasn't reported yet)
    Pause / Resume ─► stop after the current piece of evidence, carry on later
    At the end: a recommendation with conditions and a summary for procurement (drafted, not sent)
"""

from __future__ import annotations

import time

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from checks import CHECKS, SEV, TITLE, VENDORS, assess, schedule
from a2ui_kit import guard
from intake import EXAMPLE, hold, llm_document, rule_document

MARK = {"queued": "○ Queued", "running": "… Running", "done": "✓ Done", "needs": "⚑ Needs you"}


class VendorDueDiligenceAgent:
    title = "Vendor due diligence agent (A2UI)"
    greeting = ("I run third-party due diligence on a new vendor and show the evidence as it comes in. Try "
                "*\"Run due diligence on Kestrel Analytics\"* (a data vendor) or *\"Northbay Metals\"* (a parts supplier).")

    def __init__(self, delay: float = 0.6):
        self.delay = delay

    # ------------------------------------------------------------ turns
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That due-diligence screen is out of date.")
            name, ctx = act.get("name"), act.get("context") or {}
            if name == "pause":
                return self._pause(session)
            if name == "resume":
                return self._resume(session)
            if name in ("clear_match", "confirm_match"):
                return self._decide(session, name, str(ctx.get("note") or "").strip())
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        t = text.lower()
        vendor = next((k for k in VENDORS if k in t), None)
        if vendor and ("run" not in st or any(w in t for w in ("run", "start", "check", "due diligence", "screen"))):
            return self._start(session, vendor)
        if "run" not in st:
            return Turn(reply="Which vendor? I have Kestrel Analytics and Northbay Metals.")
        if t in ("pause", "stop", "wait"):
            return self._pause(session)
        if t in ("resume", "continue", "carry on"):
            return self._resume(session)
        return self._document(session, llm, text)

    def stream(self, session: Session):
        st = session.state
        run = st.get("run")
        if not run or run["streaming"]:
            return
        run["streaming"] = True
        try:
            while run["cursor"] < len(run["plan"]) and not run["pause_requested"]:
                e = run["plan"][run["cursor"]]
                run["cursor"] += 1
                self._land(run, e)
                reply = ""
                if e.flag == "sanctions" and "sanctions" not in run["decisions"]:
                    reply = ("⚑ Possible sanctions match on a director. I'll keep running the other checks; the "
                             "recommendation waits for your decision on the card.")
                yield Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])
                if self.delay:
                    time.sleep(self.delay)
            if run["cursor"] >= len(run["plan"]):
                run["done"], run["paused"] = True, False
                a = self._assess(run)
                yield Turn(reply=f"All ten checks are in. {a['recommendation']}: {a['why']}",
                           messages=[b.update_data_model(st["sid"], self._data(st))])
            else:
                run["paused"], run["pause_requested"] = True, False
                yield Turn(reply=f"Paused with {run['cursor']} of {len(run['plan'])} pieces of evidence in. Press Resume to carry on.",
                           messages=[b.update_data_model(st["sid"], self._data(st))])
        finally:
            run["streaming"] = False

    # ------------------------------------------------------------ work
    def _land(self, run: dict, e) -> None:
        doc = run["documents"].get(e.check)
        if doc and e.condition and e.severity != "info":
            e.resolved_by = doc
        run["found"].append(e)

    def _assess(self, run: dict) -> dict:
        return assess(run["vendor"], run["found"], run["decisions"], run["done"])

    def _status(self, run: dict, key: str) -> str:
        total = len(run["vendor"].checks.get(key, []))
        got = [e for e in run["found"] if e.check == key]
        if any(e.flag and e.flag not in run["decisions"] for e in got):
            return "needs"
        if total and len(got) == total:
            return "done"
        return "running" if got or self._started(run, key) else "queued"

    def _started(self, run: dict, key: str) -> bool:
        order = [k for k, _ in CHECKS]
        done_or_running = {e.check for e in run["found"]}
        if not done_or_running:
            return run["cursor"] > 0 and order.index(key) < 3
        last = max(order.index(k) for k in done_or_running)
        return order.index(key) <= last

    def _data(self, st: dict) -> dict:
        run = st["run"]
        v = run["vendor"]
        a = self._assess(run)
        flags = [e for e in run["found"] if e.flag and e.flag not in run["decisions"]]
        sev_word = {"info": "", "low": "Low", "medium": "Medium", "high": "High"}
        evidence = []
        for e in reversed(run["found"]):
            tag = (f"resolved: {e.resolved_by}" if e.resolved_by else
                   f"cleared by you: {run['notes'].get(e.flag, '')}" if e.flag and run["decisions"].get(e.flag) == "cleared" else
                   "confirmed by you" if e.flag and run["decisions"].get(e.flag) == "confirmed" else
                   sev_word[e.severity])
            evidence.append({"head": f"**{TITLE[e.check]}**{' · ' + tag if tag else ''}",
                             "detail": f"{e.finding}. *Source: {e.source}.*"})
        status = "Done" if run["done"] else "Paused" if run["paused"] else "Running"
        return {
            "status": status,
            "header": f"{v.service} · {v.tier} inherent risk (annual value ₹{v.annual_value / 1e5:g} lakh)",
            "kpi": {"checks": f"{sum(self._status(run, k) == 'done' for k, _ in CHECKS)} of {len(CHECKS)}",
                    "evidence": f"{run['cursor']} of {len(run['plan'])}", "score": f"{a['score']} · {a['band']}",
                    "rec": a["recommendation"]},
            "why": a["why"],
            "checks": [{"line": f"{MARK[self._status(run, k)]} · **{t}**"} for k, t in CHECKS],
            "evidence": evidence or [{"head": "Starting…", "detail": ""}],
            "flags": [{"head": f"**Possible match · {TITLE[e.check]}**", "detail": e.finding, "note": ""} for e in flags],
            "has_flags": bool(flags),
            "conditions": [{"line": f"- {c}"} for c in a["conditions"]] or [{"line": "No conditions so far."}],
            "documents": [{"line": f"{TITLE[k]}: {d}"} for k, d in run["documents"].items()]
                         or [{"line": "None yet. Tell me when you receive one, for example \"SOC 2 Type II report received\"."}],
            "summary": self._summary(run, a),
        }

    def _summary(self, run: dict, a: dict) -> str:
        v = run["vendor"]
        if not run["done"]:
            return "The summary is written when all checks are in."
        lines = [f"**Due diligence summary: {v.name}** (draft for procurement, not sent)",
                 f"Service: {v.service}. Inherent risk {v.tier}; residual score {a['score']} ({a['band']}).",
                 f"Recommendation: **{a['recommendation']}**. {a['why']}"]
        if run["decisions"].get("sanctions") == "cleared":
            lines.append(f"Sanctions: possible match cleared by the reviewer: {run['notes'].get('sanctions')}.")
        if a["conditions"]:
            lines.append("Conditions: " + "; ".join(a["conditions"]) + ".")
        if run["documents"]:
            lines.append("Documents the reviewer says were received (file them with the record): "
                         + "; ".join(run["documents"].values()) + ".")
        return "\n\n".join(lines)

    # ------------------------------------------------------------ actions
    def _start(self, session: Session, key: str) -> Turn:
        st = session.state
        v = VENDORS[key]()
        st["run"] = {"vendor": v, "plan": schedule(v), "cursor": 0, "found": [], "decisions": {}, "notes": {},
                     "documents": {}, "paused": False, "pause_requested": False, "done": False, "streaming": False}
        old, sid = st.get("sid"), session.new_surface_id("dd")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "why", "controls", "flags", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Due diligence · {v.name}"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("sub", b.path("/header"), variant="caption"),
            b.row("kpis", ["k_checks", "k_ev", "k_score", "k_rec"]),
            b.kpi_tile("k_checks", "Checks complete", b.path("/kpi/checks")),
            b.kpi_tile("k_ev", "Evidence in", b.path("/kpi/evidence")),
            b.kpi_tile("k_score", "Residual risk", b.path("/kpi/score")),
            b.kpi_tile("k_rec", "Recommendation", b.path("/kpi/rec")),
            b.text("why", b.path("/why"), variant="caption"),
            b.row("controls", ["c_help", "c_pause", "c_resume"], align="center", justify="end"),
            b.text("c_help", "Evidence lands as it's found. Tell me about documents you receive at any time.", variant="caption"),
            *b.labelled_button("c_pause", "Pause", "pause", variant="borderless", user_message="Pause"),
            *b.labelled_button("c_resume", "Resume", "resume", variant="primary", user_message="Resume"),
            {"id": "flags", "component": "List", "children": {"path": "/flags", "componentId": "f_card"}},
            b.card("f_card", "f_body"),
            b.column("f_body", ["f_head", "f_detail", "f_note", "f_btns"]),
            b.text("f_head", b.path("head")),
            b.text("f_detail", b.path("detail")),
            b.text_field("f_note", "Why it's not the same person (needed to clear)", "note",
                         placeholder="For example: date of birth differs by 27 years"),
            b.row("f_btns", ["f_clear", "f_confirm"], justify="end"),
            *b.labelled_button("f_clear", "Not the same person", "clear_match", context={"note": b.path("note")},
                               checks=[b.required_check("note", "Write why it isn't the same person.")]),
            *b.labelled_button("f_confirm", "Confirm match", "confirm_match", variant="borderless"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Evidence", "child": "ev"}, {"title": "Checks", "child": "chk"},
                {"title": "Conditions", "child": "cond"}, {"title": "Documents", "child": "docs"},
                {"title": "Summary", "child": "summary"}]},
            {"id": "ev", "component": "List", "children": {"path": "/evidence", "componentId": "ev_card"}},
            b.card("ev_card", "ev_body"),
            b.column("ev_body", ["ev_head", "ev_detail"]),
            b.text("ev_head", b.path("head")),
            b.text("ev_detail", b.path("detail"), variant="caption"),
            {"id": "chk", "component": "List", "children": {"path": "/checks", "componentId": "chk_row"}},
            b.text("chk_row", b.path("line")),
            {"id": "cond", "component": "List", "children": {"path": "/conditions", "componentId": "cond_row"}},
            b.text("cond_row", b.path("line")),
            {"id": "docs", "component": "List", "children": {"path": "/documents", "componentId": "doc_row"}},
            b.text("doc_row", b.path("line")),
            b.text("summary", b.path("/summary")),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        return Turn(reply=f"Starting ten checks on {v.name}, three at a time. Evidence will appear as it's found.",
                    messages=msgs, stream=True)

    def _pause(self, session: Session) -> Turn:
        run = session.state.get("run")
        if not run or run["done"]:
            return Turn(reply="Nothing is running.")
        if run["paused"]:
            return Turn(reply="Already paused.")
        run["pause_requested"] = True
        return Turn(reply="Pausing after the next piece of evidence.")

    def _resume(self, session: Session) -> Turn:
        run = session.state.get("run")
        if not run or run["done"]:
            return Turn(reply="Nothing to resume.")
        if not run["paused"]:
            return Turn(reply="It's already running.")
        run["paused"] = False
        return Turn(reply="Resuming.", stream=True)

    def _decide(self, session: Session, name: str, note: str) -> Turn:
        st = session.state
        run = st["run"]
        if not any(e.flag == "sanctions" for e in run["found"]) or "sanctions" in run["decisions"]:
            return Turn(reply="There's no open match to decide.")
        if name == "clear_match":
            if len(note) < 10:
                return Turn(reply="Write why it isn't the same person, so the record shows the reason.")
            run["decisions"]["sanctions"], run["notes"]["sanctions"] = "cleared", note
            reply = "Cleared, with your note on the record."
        else:
            run["decisions"]["sanctions"] = "confirmed"
            reply = "Confirmed. The recommendation is now Reject, and onboarding should stop."
        a = self._assess(run)
        if run["done"]:
            reply += f" {a['recommendation']}: {a['why']}"
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _document(self, session: Session, llm: LLM, text: str) -> Turn:
        st = session.state
        run = st["run"]
        notes: list[str] = []
        if llm.is_mock:
            d = rule_document(text)
        else:
            try:
                d = llm_document(llm, text)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                d = rule_document(text)
        if d.check and not d.problem and (h := hold(text)):
            return Turn(reply=guard.question(h, EXAMPLE), notes=notes)
        if not d.check:
            return Turn(reply="I can record a SOC 2 or ISO 27001 report, a signed data processing agreement, higher "
                              "cyber cover, or a pollution board clearance. Which did you receive?", notes=notes)
        if d.problem:
            return Turn(reply=d.problem, notes=notes)
        relevant = run["vendor"].checks.get(d.check, [])
        if not any(e.condition and e.severity != "info" for e in relevant):
            return Turn(reply=f"Thanks, but {run['vendor'].name} has no open finding that a {d.label.lower()} resolves.",
                        notes=notes)
        label = f"{d.detail} (the reviewer's word; file the document)"
        run["documents"][d.check] = label
        hits = [e for e in run["found"] if e.check == d.check and e.condition and e.severity != "info"]
        for e in hits:
            e.resolved_by = label
        when = "It resolves the finding already in." if hits else "That check hasn't reported yet; I'll apply it when it does."
        a = self._assess(run)
        reply = f"Recorded: {d.label}. {when} Recommendation now: {a['recommendation']}."
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))], notes=notes)
