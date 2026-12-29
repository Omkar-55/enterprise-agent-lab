"""Onboarding plans across HR, IT, facilities and the manager.

Each role has a task template. Tasks have an owner team, a lead time in
working days, prerequisites, and a deadline relative to the start date
(negative = before day 1). The scheduler works backwards from the start date
to when each task has to begin, and flags any that can't finish in time from
today. Everything is invented for the demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

TODAY = date(2026, 12, 29)
HOLIDAYS = {date(2027, 1, 1), date(2027, 1, 14), date(2027, 1, 26)}


@dataclass
class Task:
    id: str
    title: str
    team: str
    lead_days: int  # working days of effort or waiting
    due_offset: int  # working days relative to the start date (0 = day 1)
    needs: list[str] = field(default_factory=list)
    roles: set[str] | None = None  # None = every role
    fallback: str = ""  # what to do if it can't be done in time
    # filled by the scheduler
    due: date | None = None
    start_by: date | None = None
    state: str = "todo"


ROLES = {"engineer": "Software engineer", "sales": "Sales executive", "store": "Store manager"}
TEAMS = ["HR", "IT", "Facilities", "Manager", "Buddy"]


def template(role: str) -> list[Task]:
    tasks = [
        Task("offer", "Signed offer and joining documents received", "HR", 1, -8),
        Task("bgv", "Background verification cleared", "HR", 5, -2, ["offer"],
             fallback="Start on conditional access: no customer data until it clears"),
        Task("email", "Email and single sign-on account created", "IT", 1, -2, ["offer"]),
        Task("laptop", "Laptop ordered, imaged and ready", "IT", 7, -1, ["offer"], {"engineer", "sales"},
             fallback="Issue a loaner from the IT pool for the first weeks"),
        Task("access", "Role access granted (code repos, CI)", "IT", 2, 0, ["email", "bgv"], {"engineer"}),
        Task("crm", "CRM licence and territory set up", "IT", 2, 0, ["email", "bgv"], {"sales"}),
        Task("pos", "Store systems and cash-office access", "IT", 2, 0, ["email", "bgv"], {"store"}),
        Task("badge", "Building badge printed", "Facilities", 2, -1, ["bgv"],
             fallback="Visitor pass with escort until the badge is ready"),
        Task("desk", "Desk and locker assigned", "Facilities", 1, -1, ["offer"], {"engineer", "sales"}),
        Task("buddy", "Buddy named and intro set up", "Manager", 1, -3, ["offer"]),
        Task("plan30", "30-60-90 day goals written", "Manager", 2, 0, ["offer"]),
        Task("day1", "Day 1 schedule shared with the new hire", "Manager", 1, -1, ["buddy"]),
        Task("lunch", "Team lunch on day 1", "Buddy", 1, 0, ["buddy"]),
        Task("safety", "Store safety and cash-handling training booked", "HR", 3, 2, ["offer"], {"store"}),
        Task("payroll", "Added to payroll and benefits", "HR", 2, 5, ["offer", "bgv"]),
    ]
    out = [t for t in tasks if t.roles is None or role in t.roles]
    out[0].state = "done"  # the offer is already signed when a plan is made
    return out


def is_workday(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def add_workdays(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    while n:
        d += timedelta(days=step)
        if is_workday(d):
            n -= step
    return d


def workdays_between(a: date, b: date) -> int:
    """Working days from a (exclusive) to b (inclusive); negative if b is before a."""
    if b < a:
        return -workdays_between(b, a)
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if is_workday(d):
            n += 1
    return n


def schedule(tasks: list[Task], start: date) -> None:
    """Due date from the start date; latest start = due minus lead time; prerequisites move it earlier."""
    by_id = {t.id: t for t in tasks}
    for t in tasks:
        t.due = add_workdays(start, t.due_offset) if t.due_offset else start
    # A prerequisite must be done before its dependants can start.
    changed = True
    while changed:
        changed = False
        for t in tasks:
            t.start_by = add_workdays(t.due, -t.lead_days)
            for n in t.needs:
                p = by_id.get(n)
                if p and p.due > t.start_by:
                    p.due = t.start_by
                    changed = True


def risks(tasks: list[Task], today: date = TODAY) -> list[Task]:
    """Tasks not done (and not covered by a fallback) whose latest start date has already passed."""
    return [t for t in tasks if t.state == "todo" and t.start_by < today]


def earliest_safe_start(role: str, today: date = TODAY) -> date:
    d = today
    for _ in range(60):
        d = add_workdays(d, 1)
        ts = template(role)
        schedule(ts, d)
        if not risks(ts, today):
            return d
    return d


def blocked_by(tasks: list[Task], tid: str) -> list[Task]:
    by_id = {t.id: t for t in tasks}
    return [by_id[n] for n in by_id[tid].needs if n in by_id and by_id[n].state != "done"]
