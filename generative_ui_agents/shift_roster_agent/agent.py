"""Store shift roster: forecast in, a lawful roster out, and changes in plain words.

    "build next week's roster" ─► solve: coverage from the order forecast,
                                  hard rules from labour law, soft ones from
                                  contracts and preferences
    "Ravi can't work Friday"   ─► the change is read (model or rules), checked
                                  against the staff list, and the roster is
                                  repaired with as few moves as possible; the
                                  same surface updates in place with a diff
    Edit tab                   ─► a manual assignment: hard rules refuse it,
                                  soft rules need a reason
    Publish                    ─► only with no hard breaks, and open gaps
                                  acknowledged by the manager
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import Change, llm_change, rule_change
from roster import (DAYS, FORECAST, ROLES, SHIFT_HOURS, SHIFTS, all_violations, cost, diff, gaps, needed,
                    shifts_of, solve, staff, violations)

ROLE_LABEL = {"lead": "Shift lead", "picker": "Picker", "packer": "Packer"}


def inr(x: int) -> str:
    s = str(x)
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


class ShiftRosterAgent:
    title = "Shift roster agent (A2UI)"
    greeting = (
        "I plan next week's shifts for the Koramangala dark store from the order forecast. Say *\"build next "
        "week's roster\"*, then tell me changes the way you'd tell a colleague, like *\"Ravi can't work Friday\"* "
        "or *\"Vikram can work Sunday\"*."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if "people" not in st:
            st.update(people=staff(), roster=None, live=set(), sid=None, published=False)
        if action:
            return self._on_action(session, action["action"])
        text = message or ""
        if st["roster"] is None or any(w in text.lower() for w in ("build", "start over", "new roster", "rebuild")):
            return self._build(session)
        return self._change_from_text(session, llm, text)

    def _on_action(self, session: Session, act: dict) -> Turn:
        st = session.state
        if act.get("surfaceId") not in st["live"]:
            return Turn(reply="That roster is out of date.")
        name, ctx = act.get("name"), act.get("context") or {}
        if name == "assign":
            return self._assign(session, ctx.get("edit") or {})
        if name == "publish":
            return self._publish(session, bool(ctx.get("ack")))
        return Turn(reply=f"I don't know how to handle '{name}'.")

    # -------------------------------------------------------------- data
    def _data(self, st: dict) -> dict:
        people, roster = st["people"], st["roster"]
        week = []
        for pid, p in people.items():
            mine = set(shifts_of(roster, pid))
            row = {"name": p.name, "role": " / ".join(ROLE_LABEL[r] for r in p.roles)}
            for d in DAYS:
                cell = next((s for s in SHIFTS if (d, s) in mine), "")
                role = next((r for r in ROLES if cell and pid in roster[(d, cell)][r]), "")
                off = (d, "*") in p.unavailable
                row[d] = (f"{cell}·{role[:2]}" if cell else ("✗" if off else "–"))
            hours = len(mine) * SHIFT_HOURS
            row["hours"] = f"{hours} / {p.max_hours}"
            week.append(row)
        coverage = []
        need_total = have_total = 0
        for d in DAYS:
            for s in SHIFTS:
                need = needed(d, s)
                have = {r: len(roster[(d, s)][r]) for r in ROLES}
                need_total += sum(need.values())
                have_total += sum(min(have[r], need[r]) for r in ROLES)
                short = [f"{need[r] - have[r]} {r}" for r in ROLES if have[r] < need[r]]
                coverage.append({"slot": f"{d} {SHIFTS[s][0]}", "orders": str(FORECAST[d][s]),
                                 **{r: f"{have[r]}/{need[r]}" for r in ROLES},
                                 "status": "⚠️ short " + ", ".join(short) if short else "✅"})
        v = all_violations(roster, people)
        g = gaps(roster)
        issues = [{"kind": "Gap", "detail": f"{x['day']} {SHIFTS[x['shift']][0].lower()}: {x['short']} {x['role']} short"}
                  for x in g]
        issues += [{"kind": "Law (blocks)" if k == "hard" else "Contract or preference", "detail": m} for k, m in v]
        return {
            "kpi": {"coverage": f"{round(100 * have_total / need_total)}%", "cost": inr(cost(roster, people)),
                    "gaps": str(sum(x["short"] for x in g)), "issues": str(len(v))},
            "week": week, "coverage": coverage, "issues": issues or [{"kind": "–", "detail": "Nothing to fix"}],
            "edit": {"person": [], "day": [], "shift": [], "role": [], "reason": ""},
            "ack": False,
            "status": "Published (demo)" if st["published"] else "Draft",
        }

    # ------------------------------------------------------------- build
    def _build(self, session: Session) -> Turn:
        st = session.state
        st["roster"] = solve(st["people"])
        st["published"] = False
        old, sid = st["sid"], session.new_surface_id("roster")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        people = st["people"]
        day_cols = [{"key": d, "label": d} for d in DAYS]
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Next week's roster · Koramangala dark store"),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("sub", f"Morning 07–15, evening 15–23. One picker per {90} orders and one packer per {150} "
                          "orders a shift, and a shift lead on every shift.", variant="caption"),
            b.row("kpis", ["k_cov", "k_cost", "k_gaps", "k_iss"]),
            b.kpi_tile("k_cov", "Coverage", b.path("/kpi/coverage")),
            b.kpi_tile("k_cost", "Labour cost", b.path("/kpi/cost")),
            b.kpi_tile("k_gaps", "Open slots", b.path("/kpi/gaps")),
            b.kpi_tile("k_iss", "Rule issues", b.path("/kpi/issues")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Week", "child": "week_tab"}, {"title": "Coverage", "child": "coverage"},
                {"title": "Issues", "child": "issues"}, {"title": "Edit", "child": "edit_tab"},
                {"title": "Publish", "child": "pub_tab"}]},
            b.column("week_tab", ["legend", "week"]),
            b.text("legend", "M = morning, E = evening; ·le lead, ·pi picker, ·pa packer; ✗ unavailable.",
                   variant="caption"),
            b.data_table("week", [{"key": "name", "label": "Name"}, {"key": "role", "label": "Can do"}, *day_cols,
                                  {"key": "hours", "label": "Hours / contract"}], b.path("/week")),
            b.data_table("coverage", [{"key": "slot", "label": "Shift"}, {"key": "orders", "label": "Orders"},
                                      {"key": "lead", "label": "Lead"}, {"key": "picker", "label": "Pickers"},
                                      {"key": "packer", "label": "Packers"}, {"key": "status", "label": ""}],
                         b.path("/coverage")),
            b.data_table("issues", [{"key": "kind", "label": "Type"}, {"key": "detail", "label": "Detail"}],
                         b.path("/issues")),
            b.column("edit_tab", ["e_help", "e_person", "e_day", "e_shift", "e_role", "e_reason", "e_btn"]),
            b.text("e_help", "Labour-law breaks are refused. Going over a contract or against a preference needs "
                             "a reason, which is kept with the roster.", variant="caption"),
            b.choice("e_person", "Person", "/edit/person", [(pid, p.name) for pid, p in people.items()],
                     checks=[b.required_check("/edit/person", "Pick a person.")]),
            b.choice("e_day", "Day", "/edit/day", [(d, d) for d in DAYS], chips=True,
                     checks=[b.required_check("/edit/day", "Pick a day.")]),
            b.choice("e_shift", "Shift", "/edit/shift", [("M", "Morning"), ("E", "Evening"), ("off", "Day off")],
                     chips=True, checks=[b.required_check("/edit/shift", "Pick a shift.")]),
            b.choice("e_role", "Role", "/edit/role", [(r, ROLE_LABEL[r]) for r in ROLES], chips=True),
            b.text_field("e_reason", "Reason (needed for contract or preference exceptions)", "/edit/reason"),
            *b.labelled_button("e_btn", "Apply change", "assign", variant="primary", context={"edit": b.path("/edit")},
                               checks=[b.required_check("/edit/person", "Pick a person."),
                                       b.required_check("/edit/day", "Pick a day."),
                                       b.required_check("/edit/shift", "Pick a shift.")],
                               user_message="Applied a roster change"),
            b.column("pub_tab", ["p_help", "p_ack", "p_btn"]),
            b.text("p_help", "Publishing sends each person their shifts (demo: drafts only). Open slots go to the "
                             "relief pool if you tick the box.", variant="caption"),
            b.checkbox("p_ack", "I'll arrange cover for any open slots", "/ack"),
            *b.labelled_button("p_btn", "Publish roster (demo)", "publish", variant="primary",
                               context={"ack": b.path("/ack")}, user_message="Published the roster"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        g = gaps(st["roster"])
        open_slots = sum(x["short"] for x in g)
        reply = "Here's next week. Every shift has a lead, and " + (
            "all slots are filled. " if not g else
            f"{open_slots} slot{'s are' if open_slots > 1 else ' is'} still open: "
            + "; ".join(f"{x['day']} {SHIFTS[x['shift']][0].lower()} {x['role']}" for x in g) + ". ")
        reply += "Tell me about any changes in plain words."
        return Turn(reply=reply, messages=msgs)

    # ----------------------------------------------------------- changes
    def _change_from_text(self, session: Session, llm: LLM, text: str) -> Turn:
        st = session.state
        notes: list[str] = []
        if llm.is_mock:
            c = rule_change(text, st["people"])
        else:
            try:
                c = llm_change(llm, text, st["people"])
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                c = rule_change(text, st["people"])
        if not c.person or not c.days:
            missing = "who" if not c.person else "which day"
            return Turn(reply=f"I couldn't tell {missing} you mean. Try something like \"Ravi can't work Friday\".",
                        notes=notes)
        return self._apply_change(session, c, notes)

    def _apply_change(self, session: Session, c: Change, notes: list[str]) -> Turn:
        st = session.state
        p = st["people"][c.person]
        before = {k: {r: list(v) for r, v in slot.items()} for k, slot in st["roster"].items()}
        slots = list(SHIFTS) if c.shift == "*" else [c.shift]
        if c.available:
            for d in c.days:
                p.unavailable.discard((d, "*"))
                for s in slots:
                    p.unavailable.discard((d, s))
                    p.agreed.add((d, s))
        else:
            for d in c.days:
                if c.shift == "*":
                    p.unavailable.add((d, "*"))
                else:
                    p.unavailable.add((d, c.shift))
                for s in slots:
                    for r in ROLES:
                        if c.person in st["roster"][(d, s)][r]:
                            st["roster"][(d, s)][r].remove(c.person)
        st["roster"] = solve(st["people"], locked=st["roster"])
        st["published"] = False
        changes = diff(before, st["roster"], st["people"])
        what = (f"{p.name} {'can work' if c.available else 'is off'} "
                f"{', '.join(c.days)}{'' if c.shift == '*' else ' ' + SHIFTS[c.shift][0].lower()}")
        g = gaps(st["roster"])
        reply = (f"Noted: {what}. " + (f"{len(changes)} change(s): " + "; ".join(changes) + ". " if changes
                                       else "No shifts had to move. ")
                 + (f"{sum(x['short'] for x in g)} slot(s) still open." if g else "Every slot is filled."))
        return Turn(reply=reply, messages=[b.update_data_model(st["sid"], self._data(st))], notes=notes)

    def _assign(self, session: Session, e: dict) -> Turn:
        st = session.state
        first = lambda v: (v[0] if v else "") if isinstance(v, list) else (v or "")  # noqa: E731
        pid, day, shift, role = first(e.get("person")), first(e.get("day")), first(e.get("shift")), first(e.get("role"))
        reason = str(e.get("reason") or "").strip()
        people, roster = st["people"], st["roster"]
        if pid not in people or day not in DAYS or shift not in [*SHIFTS, "off"]:
            return Turn(reply="Pick a person, a day and a shift.")
        p = people[pid]
        trial = {k: {r: [x for x in v if not (k[0] == day and x == pid)] for r, v in slot.items()}
                 for k, slot in roster.items()}
        if shift != "off":
            role = role or next((r for r in p.roles), "")
            if role not in p.roles:
                return Turn(reply=f"{p.name} isn't trained as a {role}.")
            trial[(day, shift)][role].append(pid)
        new = [v for v in violations(trial, people, pid) if v not in violations(roster, people, pid)]
        hard = [m for k, m in new if k == "hard"]
        soft = [m for k, m in new if k == "soft"]
        if hard:
            return Turn(reply="I can't do that: " + "; ".join(hard) + ".")
        if soft and len(reason) < 10:
            return Turn(reply="That goes against " + "; ".join(soft) + ". Add a reason and apply again.")
        if shift != "off" and soft:
            p.agreed.add((day, shift))
        before = roster
        st["roster"] = trial
        st["published"] = False
        changes = diff(before, trial, people)
        g = gaps(trial)
        return Turn(reply=("Done: " + "; ".join(changes) + "." if changes else "No change.")
                          + (f" Reason noted: {reason}." if soft else "")
                          + (f" {sum(x['short'] for x in g)} slot(s) open." if g else " Every slot is filled."),
                    messages=[b.update_data_model(st["sid"], self._data(st))])

    def _publish(self, session: Session, ack: bool) -> Turn:
        st = session.state
        hard = [m for k, m in all_violations(st["roster"], st["people"]) if k == "hard"]
        if hard:
            return Turn(reply="Can't publish with labour-law breaks: " + "; ".join(hard))
        g = gaps(st["roster"])
        if g and not ack:
            return Turn(reply=f"{sum(x['short'] for x in g)} slot(s) are open. Tick the box to say you'll arrange "
                              "cover, then publish.")
        st["published"] = True
        return Turn(reply=f"Published (demo). Each of the {len(st['people'])} people would get their shifts; "
                          "nothing was actually sent." + (" Open slots go to the relief pool." if g else ""),
                    messages=[b.update_data_model(st["sid"], self._data(st))])
