"""Month-end bank reconciliation as a long-running agent whose screen updates live.

    "Start the reconciliation" ─► surface opens, then the run streams: every
           batch of statement lines updates progress, matches, exceptions and
           the live log in place (server-sent events)
    Pause ─► the run stops after the current batch
    A correction while paused ("allow up to ₹50 short as bank charges",
           "ACME PVT LTD is Acme Private Limited", "skip the salary lines")
           ─► rule added, earlier exceptions checked again, screen updated
    Resume ─► the run carries on from where it paused, under the new rules
    At the end: outstanding invoices, a bank-charges journal (drafted, not
           posted) and what's still for a person
"""

from __future__ import annotations

import time

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from a2ui_kit import guard
from intake import EXAMPLE, MAX_TOLERANCE, hold, llm_correction, rule_correction
from recon import ACCOUNT, PERIOD, Rules, data, inr, match_line

BATCH = 4
KIND = {"exact": "invoice number", "name": "payee and amount", "split": "one payment, two invoices",
        "charges": "within bank charges", "excluded": "excluded by your rule"}
EXC = {"duplicate": "Possible duplicate", "short": "Short payment", "no_match": "No match"}


class BankReconciliationAgent:
    title = "Bank reconciliation agent (A2UI)"
    greeting = (f"I reconcile the {PERIOD} statement for the {ACCOUNT.lower()} against open invoices, and the screen "
                "updates as I go. Say *\"Start the reconciliation\"*. You can pause me, correct a rule, and resume.")

    def __init__(self, delay: float = 0.8):
        self.delay = delay  # seconds between batches, so people can watch and pause; tests use 0

    # ------------------------------------------------------------ turns
    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That reconciliation screen is out of date.")
            name = act.get("name")
            if name == "pause":
                return self._pause(session)
            if name == "resume":
                return self._resume(session)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = (message or "").strip()
        t = text.lower()
        if any(w in t for w in ("start", "restart", "begin", "reconcile", "run it")):
            return self._start(session)
        if "run" not in st:
            return Turn(reply="Say \"Start the reconciliation\" and I'll match the December statement against open "
                              "invoices, live. You can pause me to correct a rule.")
        if t in ("pause", "stop", "hold on", "wait"):
            return self._pause(session)
        if t in ("resume", "continue", "carry on", "go on"):
            return self._resume(session)
        return self._correct(session, llm, text)

    def stream(self, session: Session):
        """Yields one turn per batch until the run ends or is paused. Called by GET /api/stream."""
        st = session.state
        run = st.get("run")
        if not run or run["streaming"]:
            return
        run["streaming"] = True
        try:
            while run["cursor"] < len(run["bank"]) and not run["pause_requested"]:
                batch = run["bank"][run["cursor"]:run["cursor"] + BATCH]
                run["working"] = f"Working on {batch[0].id} to {batch[-1].id}"
                for line in batch:
                    self._decide(run, line)
                run["cursor"] += len(batch)
                yield Turn(messages=[b.update_data_model(st["sid"], self._data(st))])
                if self.delay:
                    time.sleep(self.delay)
            if run["cursor"] >= len(run["bank"]):
                run["done"], run["paused"], run["working"] = True, False, "Done"
                yield Turn(reply=self._summary(run), messages=[b.update_data_model(st["sid"], self._data(st))])
            else:
                run["paused"], run["pause_requested"] = True, False
                last = run["bank"][run["cursor"] - 1].id if run["cursor"] else "the start"
                run["working"] = f"Paused after {last}"
                yield Turn(reply=f"Paused after {last}. Tell me a correction, or press Resume.",
                           messages=[b.update_data_model(st["sid"], self._data(st))])
        finally:
            run["streaming"] = False

    # ------------------------------------------------------------ work
    def _decide(self, run: dict, line) -> None:
        o = match_line(line, run["open"], run["matched_today"], run["rules"])
        run["outcomes"][line.id] = o
        if o.status == "matched":
            run["matched_today"].append((line.day, line.narration, line.amount))
        verdict = (f"matched ({KIND[o.kind]}): {o.detail}" if o.status == "matched" else
                   o.detail if o.status == "excluded" else f"{EXC[o.kind].lower()}")
        run["log"].insert(0, {"line": f"**{line.id}** {line.day:%d %b} · {line.narration} · {inr(line.amount)} → {verdict}"})
        del run["log"][12:]

    def _recheck(self, run: dict) -> tuple[int, int]:
        """Check earlier exceptions again under the current rules. Returns (checked, now cleared)."""
        by_id = {x.id: x for x in run["bank"]}
        todo = [i for i, o in run["outcomes"].items() if o.status == "exception" and o.kind != "duplicate"]
        cleared = 0
        for i in todo:
            line = by_id[i]
            o = match_line(line, run["open"], run["matched_today"], run["rules"])
            run["outcomes"][i] = o
            if o.status != "exception":
                cleared += 1
                if o.status == "matched":
                    run["matched_today"].append((line.day, line.narration, line.amount))
                run["log"].insert(0, {"line": f"**{i}** rechecked → "
                                              + (f"matched ({KIND[o.kind]}): {o.detail}" if o.status == "matched"
                                                 else o.detail)})
        del run["log"][12:]
        return len(todo), cleared

    # ------------------------------------------------------------ data
    def _data(self, st: dict) -> dict:
        run = st["run"]
        by_id = {x.id: x for x in run["bank"]}
        outs = run["outcomes"]
        matched = [(i, o) for i, o in outs.items() if o.status == "matched"]
        excs = [(i, o) for i, o in outs.items() if o.status == "exception"]
        excluded = [i for i, o in outs.items() if o.status == "excluded"]
        open_amount = sum(by_id[i].amount for i, _ in excs)
        status = "Done" if run["done"] else "Paused" if run["paused"] else "Running"
        exc_cards = [{"head": f"**{i} · {EXC[o.kind]}** · {inr(by_id[i].amount)} · {by_id[i].day:%d %b}",
                      "detail": f"{by_id[i].narration}. {o.detail}"} for i, o in excs]
        if run["done"]:
            exc_cards += [{"head": f"**{x.id} · Not paid yet** · {inr(x.amount)} · due {x.due:%d %b}",
                           "detail": f"{x.vendor}: open in the ledger with no payment on the statement (timing)."}
                          for x in run["open"].values()]
        charges = [(i, o.charge) for i, o in matched if o.charge]
        return {
            "status": status,
            "working": run["working"],
            "kpi": {"done": f"{run['cursor']} of {len(run['bank'])}", "matched": str(len(matched)),
                    "exceptions": str(len(excs)), "open": inr(open_amount), "excluded": str(len(excluded))},
            "log": run["log"] or [{"line": "Starting…"}],
            "exceptions": exc_cards or [{"head": "No exceptions so far.", "detail": ""}],
            "matched": [{"bank": i, "amount": inr(by_id[i].amount), "ledger": ", ".join(o.ledger), "how": KIND[o.kind]}
                        for i, o in matched] or [{"bank": "–", "amount": "", "ledger": "", "how": ""}],
            "rules": [{"rule": r} for r in run["rules"].describe()],
            "journal": (f"Bank charges journal (draft, not posted): debit Bank charges {inr(sum(c for _, c in charges))}, "
                        f"credit Accounts payable, across {len(charges)} payments ({', '.join(i for i, _ in charges)})."
                        if charges else "No bank charges to post yet."),
        }

    def _start(self, session: Session) -> Turn:
        st = session.state
        ledger, bank = data()
        st["run"] = {"ledger": ledger, "bank": bank, "open": {x.id: x for x in ledger}, "matched_today": [],
                     "rules": Rules(), "cursor": 0, "outcomes": {}, "log": [], "working": "Starting",
                     "paused": False, "pause_requested": False, "done": False, "streaming": False}
        old, sid = st.get("sid"), session.new_surface_id("recon")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "working", "kpis", "controls", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Bank reconciliation · {ACCOUNT} · {PERIOD}"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("working", b.path("/working"), variant="caption"),
            b.row("kpis", ["k_done", "k_match", "k_exc", "k_open"]),
            b.kpi_tile("k_done", "Lines checked", b.path("/kpi/done")),
            b.kpi_tile("k_match", "Matched", b.path("/kpi/matched")),
            b.kpi_tile("k_exc", "Exceptions", b.path("/kpi/exceptions")),
            b.kpi_tile("k_open", "Unreconciled", b.path("/kpi/open")),
            b.row("controls", ["c_help", "c_pause", "c_resume"], align="center", justify="end"),
            b.text("c_help", "Pause to correct a rule; earlier exceptions are checked again when you do.",
                   variant="caption"),
            *b.labelled_button("c_pause", "Pause", "pause", variant="borderless", user_message="Pause"),
            *b.labelled_button("c_resume", "Resume", "resume", variant="primary", user_message="Resume"),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Live", "child": "log"}, {"title": "Exceptions", "child": "excs"},
                {"title": "Matched", "child": "matched"}, {"title": "Rules", "child": "rules"},
                {"title": "Journal", "child": "journal"}]},
            {"id": "log", "component": "List", "children": {"path": "/log", "componentId": "l_row"}},
            b.text("l_row", b.path("line"), variant="caption"),
            {"id": "excs", "component": "List", "children": {"path": "/exceptions", "componentId": "e_card"}},
            b.card("e_card", "e_body"),
            b.column("e_body", ["e_head", "e_detail"]),
            b.text("e_head", b.path("head")),
            b.text("e_detail", b.path("detail"), variant="caption"),
            b.data_table("matched", [{"key": "bank", "label": "Line"}, {"key": "amount", "label": "Amount"},
                                     {"key": "ledger", "label": "Invoice"}, {"key": "how", "label": "How"}],
                         b.path("/matched")),
            {"id": "rules", "component": "List", "children": {"path": "/rules", "componentId": "r_row"}},
            b.text("r_row", b.path("rule")),
            b.text("journal", b.path("/journal")),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        return Turn(reply=f"Reconciling {len(bank)} statement lines against {len(ledger)} open invoices, "
                          f"{BATCH} at a time.", messages=msgs, stream=True)

    def _pause(self, session: Session) -> Turn:
        run = session.state.get("run")
        if not run or run["done"]:
            return Turn(reply="Nothing is running.")
        if run["paused"]:
            return Turn(reply="Already paused.")
        run["pause_requested"] = True
        return Turn(reply="Pausing after this batch.")

    def _resume(self, session: Session) -> Turn:
        run = session.state.get("run")
        if not run or run["done"]:
            return Turn(reply="Nothing to resume. Say \"start\" to run it again.")
        if not run["paused"]:
            return Turn(reply="It's already running.")
        run["paused"] = False
        nxt = run["bank"][run["cursor"]].id
        return Turn(reply=f"Resuming from {nxt}.", stream=True)

    def _correct(self, session: Session, llm: LLM, text: str) -> Turn:
        st = session.state
        run = st["run"]
        if not run["paused"] and not run["done"]:
            return Turn(reply="I'm still running. To change a rule, press Pause first, so no batch is decided under "
                              "half the rules.")
        narrations = [x.narration for x in run["bank"]]
        notes: list[str] = []
        if llm.is_mock:
            c = rule_correction(text, narrations)
        else:
            try:
                c = llm_correction(llm, text, narrations)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                c = rule_correction(text, narrations)
        if c.kind and (h := hold(text)):
            return Turn(reply=guard.question(h, EXAMPLE), notes=notes)
        r: Rules = run["rules"]
        if c.kind == "tolerance":
            if c.amount is None:
                return Turn(reply="How much short should count as bank charges? Give an amount.", notes=notes)
            if c.amount > MAX_TOLERANCE:
                return Turn(reply=f"Above ₹{MAX_TOLERANCE} a shortfall isn't a bank charge; those stay with a person.",
                            notes=notes)
            r.tolerance = c.amount
            what = f"shortfalls up to ₹{c.amount} count as bank charges"
        elif c.kind == "alias":
            if not c.vendor or not c.bank_name or not any(c.bank_name in n for n in narrations):
                return Turn(reply="I need a payee name exactly as it appears on the statement and one of our vendors, "
                                  "for example \"ACME PVT LTD is Acme Private Limited\".", notes=notes)
            r.aliases[c.bank_name] = c.vendor
            what = f"{c.bank_name} on the statement is {c.vendor}"
        elif c.kind == "exclude":
            if not c.keyword:
                return Turn(reply="Which word on the statement marks the lines to skip?", notes=notes)
            r.exclude.append(c.keyword)
            what = f"lines mentioning {c.keyword} are reconciled elsewhere"
        else:
            return Turn(reply="I can take three kinds of correction: a bank-charge tolerance, a payee alias, or lines "
                              "to skip. Or press Resume.", notes=notes)
        checked, cleared = self._recheck(run)
        reply = (f"Rule added: {what}. " + (f"I checked the {checked} earlier exception{'s' if checked != 1 else ''} "
                 f"again; {cleared} now {'clears' if cleared == 1 else 'clear'}." if checked else
                 "There were no earlier exceptions to check again."))
        if run["done"]:
            reply += " " + self._summary(run)
        else:
            reply += " Press Resume to carry on."
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))], notes=notes)

    def _summary(self, run: dict) -> str:
        outs = run["outcomes"].values()
        m = sum(o.status == "matched" for o in outs)
        e = [o for o in outs if o.status == "exception"]
        return (f"Done: {m} of {len(run['bank'])} lines matched, {sum(o.status == 'excluded' for o in outs)} excluded, "
                f"{len(e)} for a person ({', '.join(sorted({EXC[o.kind].lower() for o in e})) or 'none'}), and "
                f"{len(run['open'])} invoices not paid yet. Nothing has been posted.")
