"""Field service dispatch board: plan the day, then re-plan as it goes wrong.

    "Plan today" ─► board surface: each technician's stops in order, every job
           with its ETA against its SLA, drive time, depot stops for parts
    "Ravi is off sick" ─► re-plan; what moved, for whom, in a Changes tab
    "New P0 at 10:15: lift stuck at Prestige Tower, Hebbal" ─► re-plan from
           10:15, keeping stops already started
    Next technician / Unlock (per job card) ─► the dispatcher overrides the
           planner; the server checks skill and shift and says what it costs
    "Send the schedules" ─► one message per technician, drafted, not sent
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from dispatch import (DAY_START, SKILLS, Job, Plan, clone, diff, eligible, hhmm, jobs, plan, sla, started,
                      summary, techs)
from intake import Intent, llm_intent, rule_intent

BADGE = {"ok": "✅ On time", "at risk": "⚠️ At risk", "missed": "⛔ SLA missed", "unassigned": "○ Unassigned"}


class FieldServiceDispatchAgent:
    title = "Field service dispatch agent (A2UI)"
    greeting = ("I plan today's maintenance jobs across the technicians and re-plan when the day changes. Try "
                "*\"Plan today\"*, then *\"Ravi is off sick\"* or a new emergency.")

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That board is out of date.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name in ("next_tech", "unlock"):
                return self._override(session, name, str(ctx.get("job") or ""))
            if name == "schedules":
                return self._schedules(session)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        roster = {t.id: t.name for t in st.get("techs") or techs()}
        notes: list[str] = []
        text = message or ""
        if llm.is_mock:
            i = rule_intent(text, roster)
        else:
            try:
                i = llm_intent(llm, text, roster)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                i = rule_intent(text, roster)
        if i.kind == "plan":
            return self._open(session, notes)
        handler = {"off": lambda: self._shift(session, i, False, notes), "back": lambda: self._shift(session, i, True, notes),
                   "new_job": lambda: self._new_job(session, i, notes), "schedules": lambda: self._schedules(session)}
        if i.kind in handler:
            first = None if "plan" in st else self._open(session, notes)
            turn = handler[i.kind]()
            if first:  # the board didn't exist yet: send it, then the change
                turn = Turn(reply=turn.reply, messages=first.messages + turn.messages, notes=notes)
            return turn
        return Turn(reply="I can plan today, take someone off or back on shift (\"Ravi is off sick\"), add a job "
                          "(\"New P1 at Metro Mall, Yeshwanthpur: fire panel in alarm\"), or draft the schedules.",
                    notes=notes)

    # ------------------------------------------------------------ data
    def _data(self, st: dict) -> dict:
        ts, js, p = st["techs"], st["jobs"], st["plan"]
        by = {s.job: s for s in p.stops}
        jb = {j.id: j for j in js}
        tname = {t.id: t.name for t in ts}
        sm = summary(ts, js, p)
        board = []
        for t in ts:
            mine = sorted((s for s in p.stops if s.tech == t.id), key=lambda s: s.arrive)
            stops = "\n".join(
                f"- {hhmm(s.arrive)} {jb[s.job].customer}, {jb[s.job].zone} · {jb[s.job].priority} · "
                f"{s.travel} min drive" + (" via depot" if s.depot else "") + ("" if s.arrive >= st["clock"] else " · started")
                for s in mine) or "- No jobs"
            board.append({"head": f"**{t.name}** · {', '.join(SKILLS[k] for k in sorted(t.skills))}"
                                  + (f" · shift ends {hhmm(t.shift_end)}" if t.on_shift else " · **off today**"),
                          "stops": stops})
        cards = []
        begun = {x.job for x in started(p, st["clock"])}
        for j in sorted(js, key=lambda j: (j.id in begun, j.due if j.id not in begun else by[j.id].arrive)):
            s = by.get(j.id)
            state = sla(j, s)
            who = tname[s.tech] if s else "nobody"
            cards.append({"job": j.id,
                          "head": f"**{j.id} · {j.customer}**, {j.site}, {j.zone} · {j.priority} · {j.tier}",
                          "sub": f"{j.note}. {SKILLS[j.skill]}, {j.duration} min. "
                                 + (f"{who} arrives {hhmm(s.arrive)}, SLA by {hhmm(j.due % 1440)}"
                                    + (" (tomorrow)" if j.due >= 1440 else "") if s else
                                    f"No qualified technician can fit it in today. SLA by {hhmm(j.due % 1440)}.")
                                 + (f". Locked to {tname[j.locked_to]} by you." if j.locked_to else ""),
                          "state": "▶ Started" if j.id in begun else BADGE[state], "sla": state})
        risky = [c for c in cards if c["sla"] != "ok"]
        changes = st.get("changes") or []
        headline = (st.get("event", "") + " " + (
            f"{len(risky)} job{'s need' if len(risky) > 1 else ' needs'} attention: "
            + "; ".join(c["head"].split("**")[1] + f" ({c['sla']})" for c in risky)
            if risky else "Every job meets its SLA.")).strip()
        return {
            "title": f"## Dispatch board · Tue 29 Dec · {hhmm(st['clock'])}",
            "status": "Needs attention" if risky else "On track",
            "kpi": {"jobs": str(sm["jobs"]), "risk": f"{sm['risk']} / {sm['missed']}", "unassigned": str(sm["unassigned"]),
                    "on_shift": str(sm["on_shift"]), "drive": f"{sm['drive']} min"},
            "headline": headline,
            "board": board, "jobs": cards,
            "changes": [{"change": c} for c in changes] or [{"change": "No changes since the plan."}],
            "drafts": st.get("drafts") or [],
        }

    def _open(self, session: Session, notes: list[str]) -> Turn:
        st = session.state
        st.update({"techs": techs(), "jobs": jobs(), "clock": DAY_START, "changes": [], "event": "", "drafts": []})
        st["plan"] = plan(st["techs"], st["jobs"])
        old, sid = st.get("sid"), session.new_surface_id("board")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", b.path("/title")),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.row("kpis", ["k_jobs", "k_risk", "k_un", "k_on", "k_drive"]),
            b.kpi_tile("k_jobs", "Jobs today", b.path("/kpi/jobs")),
            b.kpi_tile("k_risk", "At risk / missed", b.path("/kpi/risk")),
            b.kpi_tile("k_un", "Unassigned", b.path("/kpi/unassigned")),
            b.kpi_tile("k_on", "On shift", b.path("/kpi/on_shift")),
            b.kpi_tile("k_drive", "Drive time", b.path("/kpi/drive")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Jobs", "child": "jobs"}, {"title": "Technicians", "child": "board"},
                {"title": "Changes", "child": "changes"}, {"title": "Messages", "child": "msgs"}]},
            {"id": "jobs", "component": "List", "children": {"path": "/jobs", "componentId": "j_card"}},
            b.card("j_card", "j_body"),
            b.column("j_body", ["j_top", "j_sub", "j_row"]),
            b.row("j_top", ["j_head", "j_state"], align="center", justify="spaceBetween"),
            b.text("j_head", b.path("head")),
            b.status_badge("j_state", b.path("state")),
            b.text("j_sub", b.path("sub"), variant="caption"),
            b.row("j_row", ["j_unlock", "j_next"], justify="end"),
            *b.labelled_button("j_unlock", "Let the planner choose", "unlock", variant="borderless",
                               context={"job": b.path("job")}, user_message="Unlocked a job"),
            *b.labelled_button("j_next", "Next technician", "next_tech", context={"job": b.path("job")},
                               user_message="Moved a job to the next technician"),
            {"id": "board", "component": "List", "children": {"path": "/board", "componentId": "t_card"}},
            b.card("t_card", "t_body"),
            b.column("t_body", ["t_head", "t_stops"]),
            b.text("t_head", b.path("head")),
            b.text("t_stops", b.path("stops")),
            b.data_table("changes", [{"key": "change", "label": "What changed since the last plan"}], b.path("/changes")),
            b.column("msgs", ["m_help", "m_list", "m_btn"]),
            b.text("m_help", "One message per technician with their stops. Drafts only; nothing is sent.",
                   variant="caption"),
            {"id": "m_list", "component": "List", "children": {"path": "/drafts", "componentId": "m_card"}},
            b.card("m_card", "m_text"),
            b.text("m_text", b.path("text")),
            *b.labelled_button("m_btn", "Draft the schedules", "schedules", variant="primary",
                               user_message="Drafted the schedules"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        sm = summary(st["techs"], st["jobs"], st["plan"])
        return Turn(reply=f"Planned {sm['jobs']} jobs across {sm['on_shift']} technicians, {sm['drive']} minutes of "
                          f"driving. " + ("Every job meets its SLA." if not (sm["risk"] or sm["missed"] or sm["unassigned"])
                                          else f"{sm['risk']} at risk, {sm['missed']} missed, {sm['unassigned']} unassigned."),
                    messages=msgs, notes=notes)

    def _replan(self, session: Session, event: str) -> Turn:
        st = session.state
        before: Plan = st["plan"]
        on = {t.id for t in st["techs"] if t.on_shift}
        fixed = [s for s in started(before, st["clock"]) if s.tech in on]
        st["plan"] = plan(st["techs"], st["jobs"], st["clock"], fixed)
        st["changes"] = diff(before, st["plan"])
        names = {t.id: t.name.split()[0] for t in st["techs"]}
        for k, v in names.items():
            st["changes"] = [c.replace(f" {k}", f" {v}") for c in st["changes"]]
        st["event"] = event
        sm = summary(st["techs"], st["jobs"], st["plan"])
        moved = len(st["changes"])
        reply = (f"{event} Re-planned from {hhmm(st['clock'])}: {moved} change{'s' if moved != 1 else ''}"
                 + (f" ({'; '.join(st['changes'][:3])}{'; and more' if moved > 3 else ''})" if moved else "")
                 + ". " + ("Every job still meets its SLA." if not (sm["risk"] or sm["missed"] or sm["unassigned"]) else
                           f"Now {sm['risk']} at risk, {sm['missed']} missed, {sm['unassigned']} unassigned."))
        st["drafts"] = []
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _shift(self, session: Session, i: Intent, on: bool, notes: list[str]) -> Turn:
        st = session.state
        t = next((x for x in st["techs"] if x.id == i.tech), None)
        if t is None:
            return Turn(reply="I don't have that technician on the roster.", notes=notes)
        if t.on_shift == on:
            return Turn(reply=f"{t.name} is already {'on shift' if on else 'off'}.", notes=notes)
        if i.at:
            st["clock"] = max(st["clock"], i.at)
        t.on_shift = on
        locked = [j for j in st["jobs"] if j.locked_to == t.id]
        for j in locked if not on else []:
            j.locked_to = ""
        turn = self._replan(session, f"{t.name} is {'back on shift' if on else 'off'}"
                                     + (f"; {len(locked)} locked job(s) unlocked." if locked and not on else "."))
        turn.notes = notes
        return turn

    def _new_job(self, session: Session, i: Intent, notes: list[str]) -> Turn:
        st = session.state
        if not (i.customer and i.zone and i.skill):
            missing = [w for w, v in (("customer", i.customer), ("zone", i.zone), ("kind of work", i.skill)) if not v]
            return Turn(reply="For a new job I need the " + " and ".join(missing) + ". For example: \"New P1 at "
                              "Metro Mall, Yeshwanthpur: fire panel in alarm\".", notes=notes)
        if i.at:
            st["clock"] = max(st["clock"], i.at)
        n = max(int(j.id.split("-")[1]) for j in st["jobs"]) + 1
        job = Job(f"WO-{n}", i.customer, "call-in", i.zone, i.skill, i.priority or "P2", st["clock"],
                  60, "", "Gold" if i.priority in ("P0", "P1") else "Silver", (i.note or "New job")[:1].upper()
                  + (i.note or "New job")[1:])
        st["jobs"].append(job)
        turn = self._replan(session, f"New {job.priority} {job.id} at {job.customer}, {job.zone}.")
        s = next((x for x in st["plan"].stops if x.job == job.id), None)
        if s:
            name = next(t.name for t in st["techs"] if t.id == s.tech)
            turn.reply = (f"{job.id}: {name} arrives at {job.customer} at {hhmm(s.arrive)}, SLA by {hhmm(job.due)}. "
                          + turn.reply.split(". ", 1)[1])
        turn.notes = notes
        return turn

    def _override(self, session: Session, action: str, jid: str) -> Turn:
        st = session.state
        job = next((j for j in st["jobs"] if j.id == jid), None)
        if job is None:
            return Turn(reply="That job isn't on the board.")
        if any(s.job == jid for s in started(st["plan"], st["clock"])):
            return Turn(reply=f"{jid} has already started; it stays with its technician.")
        if action == "unlock":
            if not job.locked_to:
                return Turn(reply=f"{jid} isn't locked.")
            job.locked_to = ""
            return self._replan(session, f"{jid} is back with the planner.")
        names = {t.id: t.name for t in st["techs"]}
        options = eligible(st["techs"], job)
        current = next((s.tech for s in st["plan"].stops if s.job == jid), job.locked_to or "")
        if len(options) < 2 and current in options:
            return Turn(reply=f"{names[current]} is the only technician on shift who can do {SKILLS[job.skill].lower()} "
                              f"work, so {jid} can't move.")
        nxt = options[(options.index(current) + 1) % len(options)] if current in options else options[0]
        job.locked_to = nxt
        before = summary(st["techs"], st["jobs"], st["plan"])
        turn = self._replan(session, f"You moved {jid} to {names[nxt]}.")
        after = summary(st["techs"], st["jobs"], st["plan"])
        cost = after["drive"] - before["drive"]
        turn.reply += f" Drive time {'+' if cost >= 0 else ''}{cost} min."
        s = next((x for x in st["plan"].stops if x.job == jid), None)
        if s is None or sla(job, s) == "missed":
            turn.reply += (f" That {'leaves ' + jid + ' uncovered' if s is None else 'misses the ' + jid + ' SLA'}; "
                           "press Let the planner choose to undo.")
        return turn

    def _schedules(self, session: Session) -> Turn:
        st = session.state
        jb = {j.id: j for j in st["jobs"]}
        drafts = []
        for t in st["techs"]:
            if not t.on_shift:
                continue
            mine = sorted((s for s in st["plan"].stops if s.tech == t.id and s.arrive >= st["clock"]),
                          key=lambda s: s.arrive)
            if not mine:
                continue
            lines = "\n".join(f"- {hhmm(s.arrive)} {jb[s.job].customer}, {jb[s.job].site}, {jb[s.job].zone} "
                              f"({jb[s.job].id}, {jb[s.job].priority}): {jb[s.job].note}"
                              + (". Pick up the part at the depot first" if s.depot else "") for s in mine)
            drafts.append({"tech": t.id, "text": f"**To {t.name}**\n\nHi {t.name.split()[0]}, your stops from "
                                                 f"{hhmm(st['clock'])}:\n{lines}\n\nCall dispatch if anything slips."})
        st["drafts"] = drafts
        return Turn(reply=f"Drafted {len(drafts)} schedules on the Messages tab. Nothing is sent from here.",
                    messages=[b.update_data_model(st["sid"], self._data(st))])
