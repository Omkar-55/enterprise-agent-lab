"""New-hire onboarding plan across HR, IT, facilities, the manager and a buddy.

    "Ananya joins as a software engineer in Pune on 6 Jan"
        ─► plan surface: who does what by when, worked back from day 1,
           with tasks that can no longer finish in time flagged and their
           fallbacks offered
    Mark done / Use fallback (per task card) ─► server checks prerequisites
    "move the start to 13 Jan" or the date picker ─► re-plan in place
    Welcome note ─► drafted for the manager to send (not sent)
"""

from __future__ import annotations

from datetime import date

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import Joiner, llm_joiner, parse_date, rule_joiner
from onboarding import ROLES, TEAMS, TODAY, blocked_by, earliest_safe_start, risks, schedule, template

STATE = {"todo": "○ To do", "done": "✅ Done", "fallback": "↪ Fallback"}


def d(x) -> str:
    return x.strftime("%a %d %b")


class OnboardingPlanAgent:
    title = "Onboarding plan agent (A2UI)"
    greeting = ("Tell me who's joining, as what, where and when, for example *\"Ananya joins as a software engineer in "
                "Pune on 6 Jan\"*. I'll plan every team's tasks back from day 1 and flag what's already late.")

    def __init__(self, today=TODAY):
        self.today = today

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That plan is out of date.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name in ("mark_done", "use_fallback"):
                return self._task(session, name, str(ctx.get("task") or ""))
            if name == "move_start":
                start = parse_date(str(ctx.get("start") or ""), self.today) or _iso(ctx.get("start"))
                return self._move(session, start)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = message or ""
        notes: list[str] = []
        if st.get("joiner") and any(w in text.lower() for w in ("move", "push", "change", "shift")):
            return self._move(session, parse_date(text, self.today))
        if llm.is_mock:
            j = rule_joiner(text, self.today)
        else:
            try:
                j = llm_joiner(llm, text, self.today)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                j = rule_joiner(text, self.today)
        missing = [w for w, v in (("role", j.role), ("start date", j.start)) if not v]
        if missing:
            return Turn(reply=f"I need the {' and '.join(missing)}. Roles I have plans for: "
                              + ", ".join(ROLES.values()) + ".", notes=notes)
        if j.start <= self.today:
            return Turn(reply="The start date has to be after today.", notes=notes)
        return self._plan(session, j, notes)

    # ------------------------------------------------------------ data
    def _data(self, st: dict) -> dict:
        j, tasks = st["joiner"], st["tasks"]
        at_risk = {t.id for t in risks(tasks, self.today)}
        cards = []
        for t in sorted(tasks, key=lambda t: (t.start_by, t.due)):
            late = t.id in at_risk
            cards.append({
                "task": t.id,
                "headline": f"**{t.title}** · {t.team}",
                "when": f"Start by {d(t.start_by)} · due {d(t.due)}" + (" · ⚠️ already late" if late else ""),
                "needs": ("Needs: " + ", ".join(x.title for x in blocked_by(tasks, t.id))) if blocked_by(tasks, t.id) else "",
                "fallback": f"Fallback: {t.fallback}" if t.fallback and late else "",
                "state": STATE[t.state],
            })
        by_team = [{"team": team, "open": str(sum(1 for t in tasks if t.team == team and t.state == "todo")),
                    "late": str(sum(1 for t in tasks if t.team == team and t.id in at_risk))}
                   for team in TEAMS if any(t.team == team for t in tasks)]
        day1 = [t.title for t in tasks if t.due <= j.start and t.state == "todo"]
        safe = earliest_safe_start(j.role, self.today)
        return {
            "kpi": {"start": d(j.start), "open": str(sum(t.state == "todo" for t in tasks)),
                    "late": str(len(at_risk)), "safe": d(safe)},
            "headline": (f"Everything can be ready for {d(j.start)}." if not at_risk else
                         f"{len(at_risk)} task{'s are' if len(at_risk) > 1 else ' is'} already late for {d(j.start)}. "
                         f"The earliest start with nothing late is {d(safe)}, or use the fallbacks."),
            "cards": cards, "teams": by_team,
            "day1": [{"item": x} for x in day1] or [{"item": "Everything due by day 1 is done."}],
            "start_input": j.start.isoformat(),
            "welcome": (f"Hi {j.name or 'there'},\n\nWelcome to the team! You start on {j.start:%A, %d %B}"
                        + (f" at our {j.city} office" if j.city else "") + ". On day 1 you'll meet your buddy, get your "
                        "laptop and accounts, and we'll go through your first 30 days together. If anything's unclear "
                        "before then, just reply here.\n\nSee you soon,"),
        }

    def _plan(self, session: Session, j: Joiner, notes: list[str]) -> Turn:
        st = session.state
        st["joiner"] = j
        st["tasks"] = template(j.role)
        schedule(st["tasks"], j.start)
        old, sid = st.get("sid"), session.new_surface_id("plan")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## Onboarding: {j.name or 'new hire'}, {ROLES[j.role]}" + (f", {j.city}" if j.city else "")),
            b.status_badge("badge", "Plan", tone="attention"),
            b.row("kpis", ["k_start", "k_open", "k_late", "k_safe"]),
            b.kpi_tile("k_start", "Start date", b.path("/kpi/start")),
            b.kpi_tile("k_open", "Open tasks", b.path("/kpi/open")),
            b.kpi_tile("k_late", "Already late", b.path("/kpi/late")),
            b.kpi_tile("k_safe", "Earliest start, nothing late", b.path("/kpi/safe")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Tasks", "child": "cards"}, {"title": "By team", "child": "teams"},
                {"title": "Day 1", "child": "day1_tab"}, {"title": "Start date", "child": "start_tab"},
                {"title": "Welcome note", "child": "welcome_tab"}]},
            {"id": "cards", "component": "List", "children": {"path": "/cards", "componentId": "t_card"}},
            b.card("t_card", "t_body"),
            b.column("t_body", ["t_head", "t_when", "t_needs", "t_fb", "t_row"]),
            b.text("t_head", b.path("headline")),
            b.text("t_when", b.path("when"), variant="caption"),
            b.text("t_needs", b.path("needs"), variant="caption"),
            b.text("t_fb", b.path("fallback"), variant="caption"),
            b.row("t_row", ["t_state", "t_fallback", "t_done"], align="center", justify="end"),
            b.status_badge("t_state", b.path("state")),
            *b.labelled_button("t_fallback", "Use fallback", "use_fallback", variant="borderless",
                               context={"task": b.path("task")}, user_message="Used the fallback"),
            *b.labelled_button("t_done", "Mark done", "mark_done", context={"task": b.path("task")},
                               user_message="Marked a task done"),
            b.data_table("teams", [{"key": "team", "label": "Team"}, {"key": "open", "label": "Open"},
                                   {"key": "late", "label": "Late"}], b.path("/teams")),
            b.column("day1_tab", ["day1_help", "day1"]),
            b.text("day1_help", "Still open and due by day 1:", variant="caption"),
            b.data_table("day1", [{"key": "item", "label": "Task"}], b.path("/day1")),
            b.column("start_tab", ["s_help", "s_date", "s_btn"]),
            b.text("s_help", "Moving the start date re-plans every task.", variant="caption"),
            b.date_input("s_date", "Start date", "/start_input"),
            *b.labelled_button("s_btn", "Re-plan", "move_start", variant="primary",
                               context={"start": b.path("/start_input")}, user_message="Moved the start date"),
            b.column("welcome_tab", ["w_help", "w_text"]),
            b.text("w_help", "A draft for the manager to edit and send. Nothing is sent from here.", variant="caption"),
            b.text_field("w_text", "Welcome note", "/welcome", variant="longText"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        late = risks(st["tasks"], self.today)
        reply = (f"Planned {len(st['tasks'])} tasks across {len({t.team for t in st['tasks']})} teams for {d(j.start)}. "
                 + ("Nothing is late yet." if not late else
                    "Already late: " + "; ".join(f"{t.title.lower()} (should have started {d(t.start_by)})" for t in late)
                    + ". Each has a fallback, or the start can move."))
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _task(self, session: Session, action: str, tid: str) -> Turn:
        st = session.state
        t = next((x for x in st["tasks"] if x.id == tid), None)
        if t is None:
            return Turn(reply="That task isn't in the plan.")
        if action == "mark_done":
            waiting = blocked_by(st["tasks"], tid)
            if waiting:
                return Turn(reply=f"\"{t.title}\" needs " + ", ".join(f"\"{w.title}\"" for w in waiting) + " first.")
            t.state = "done"
            reply = f"Done: {t.title.lower()}."
        else:
            if not t.fallback:
                return Turn(reply=f"\"{t.title}\" has no fallback; it has to be done.")
            if t not in risks(st["tasks"], self.today):
                return Turn(reply=f"\"{t.title}\" isn't late, so it doesn't need the fallback.")
            t.state = "fallback"
            reply = f"Fallback noted for \"{t.title}\": {t.fallback}."
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))])

    def _move(self, session: Session, start) -> Turn:
        st = session.state
        if not start:
            return Turn(reply="Which date should the start move to?")
        if start <= self.today:
            return Turn(reply="The start date has to be after today.")
        st["joiner"].start = start
        done = {t.id: t.state for t in st["tasks"]}
        st["tasks"] = template(st["joiner"].role)
        for t in st["tasks"]:
            if done.get(t.id) == "done":
                t.state = "done"
        schedule(st["tasks"], start)
        late = risks(st["tasks"], self.today)
        return Turn(reply=f"Re-planned for {d(start)}. " + ("Nothing is late now." if not late else
                                                             f"{len(late)} task(s) still late."),
                    messages=[b.update_data_model(st["sid"], self._data(st))])


def _iso(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None
