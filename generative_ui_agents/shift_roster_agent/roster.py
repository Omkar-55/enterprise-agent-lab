"""A weekly roster for one dark store (a small delivery-only warehouse).

Demand forecast → staff needed per shift → a roster that follows the rules →
gaps and cost. Hard rules come from labour law and can't be overridden; soft
rules are store preferences and can be, with a reason.

Everything is invented: the store, the people and the forecast.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SHIFTS = {"M": ("Morning", 7, 15), "E": ("Evening", 15, 23)}
SHIFT_HOURS = 8
ROLES = ["lead", "picker", "packer"]

MAX_WEEK_HOURS = 48
MIN_REST_HOURS = 11
ORDERS_PER_PICKER = 90  # per shift
ORDERS_PER_PACKER = 150

# Forecast orders per shift; weekends and evenings are busier.
FORECAST = {
    day: {"M": m, "E": e}
    for day, (m, e) in zip(DAYS, [(120, 210), (115, 200), (125, 215), (130, 225), (150, 270), (190, 300), (180, 260)])
}


@dataclass
class Person:
    id: str
    name: str
    roles: list[str]  # what they can do; first is their main role
    max_hours: int  # contract hours per week
    rate: int  # ₹ per hour
    unavailable: set[tuple[str, str]] = field(default_factory=set)  # (day, shift) or (day, "*")
    prefers_no_evenings: bool = False
    agreed: set[tuple[str, str]] = field(default_factory=set)  # slots they said yes to despite a preference


def staff() -> dict[str, Person]:
    return {p.id: p for p in [
        Person("asha", "Asha", ["lead", "picker"], 48, 260),
        Person("vikram", "Vikram", ["lead", "packer"], 48, 250, {("Sun", "*")}),
        Person("meera", "Meera", ["lead", "picker"], 40, 255, prefers_no_evenings=True),
        Person("ravi", "Ravi", ["picker", "packer"], 48, 180),
        Person("sana", "Sana", ["picker"], 48, 175, {("Sat", "*")}),
        Person("john", "John", ["picker"], 32, 170, prefers_no_evenings=True),
        Person("farah", "Farah", ["picker", "packer"], 48, 178),
        Person("deepak", "Deepak", ["packer"], 48, 172),
        Person("lakshmi", "Lakshmi", ["packer", "picker"], 24, 168, {("Mon", "*"), ("Tue", "*")}),
        Person("imran", "Imran", ["picker"], 48, 176),
        Person("nikhil", "Nikhil", ["packer"], 40, 170, {("Wed", "E")}),
        Person("pooja", "Pooja", ["picker", "packer"], 48, 174),
        Person("karan", "Karan", ["picker"], 48, 172),
        Person("tara", "Tara", ["lead", "packer"], 48, 248),
    ]}


def needed(day: str, shift: str) -> dict[str, int]:
    orders = FORECAST[day][shift]
    return {"lead": 1, "picker": max(1, math.ceil(orders / ORDERS_PER_PICKER)),
            "packer": max(1, math.ceil(orders / ORDERS_PER_PACKER))}


# Roster: {(day, shift): {role: [person ids]}}
Roster = dict[tuple[str, str], dict[str, list[str]]]


def empty_roster() -> Roster:
    return {(d, s): {r: [] for r in ROLES} for d in DAYS for s in SHIFTS}


def shifts_of(roster: Roster, pid: str) -> list[tuple[str, str]]:
    return [(d, s) for (d, s), slot in roster.items() if any(pid in ids for ids in slot.values())]


def _start(day: str, shift: str) -> int:
    """Hours since Monday 00:00."""
    return DAYS.index(day) * 24 + SHIFTS[shift][1]


def violations(roster: Roster, people: dict[str, Person], pid: str) -> list[tuple[str, str]]:
    """(kind, message) for one person. kind is "hard" (law, can't override) or "soft" (preference)."""
    p = people[pid]
    mine = sorted(shifts_of(roster, pid), key=lambda x: _start(*x))
    out: list[tuple[str, str]] = []
    hours = len(mine) * SHIFT_HOURS
    if hours > MAX_WEEK_HOURS:
        out.append(("hard", f"{p.name}: {hours} h this week (legal max {MAX_WEEK_HOURS})"))
    elif hours > p.max_hours:
        out.append(("soft", f"{p.name}: {hours} h, above their {p.max_hours} h contract"))
    days = {d for d, _ in mine}
    if len(days) == 7:
        out.append(("hard", f"{p.name}: no day off this week"))
    for d in DAYS:
        if sum(1 for x in mine if x[0] == d) > 1:
            out.append(("hard", f"{p.name}: two shifts on {d}"))
    for a, b in zip(mine, mine[1:]):
        rest = _start(*b) - (_start(*a) + SHIFT_HOURS)
        if 0 <= rest < MIN_REST_HOURS:
            out.append(("hard", f"{p.name}: only {rest} h rest between {a[0]} {SHIFTS[a[1]][0].lower()} and "
                                f"{b[0]} {SHIFTS[b[1]][0].lower()} (need {MIN_REST_HOURS})"))
    for d, s in mine:
        if (d, s) in p.unavailable or (d, "*") in p.unavailable:
            out.append(("hard", f"{p.name}: marked unavailable on {d} {SHIFTS[s][0].lower()}"))
        if s == "E" and p.prefers_no_evenings and (d, s) not in p.agreed:
            out.append(("soft", f"{p.name}: prefers mornings ({d} evening)"))
    for (d, s), slot in roster.items():
        for role, ids in slot.items():
            if pid in ids and role not in p.roles:
                out.append(("hard", f"{p.name}: not trained as {role} ({d} {SHIFTS[s][0].lower()})"))
    return out


def all_violations(roster: Roster, people: dict[str, Person]) -> list[tuple[str, str]]:
    return [v for pid in people for v in violations(roster, people, pid)]


def gaps(roster: Roster) -> list[dict]:
    out = []
    for (d, s), slot in roster.items():
        need = needed(d, s)
        for role in ROLES:
            short = need[role] - len(slot[role])
            if short > 0:
                out.append({"day": d, "shift": s, "role": role, "short": short})
    return out


def _fits(roster: Roster, people: dict[str, Person], pid: str, day: str, shift: str, role: str,
          allow_soft: bool) -> bool:
    if any(pid in ids for ids in roster[(day, shift)].values()):
        return False
    roster[(day, shift)][role].append(pid)
    v = violations(roster, people, pid)
    roster[(day, shift)][role].remove(pid)
    return not any(k == "hard" for k, _ in v) and (allow_soft or not v)


def solve(people: dict[str, Person], locked: Roster | None = None) -> Roster:
    """Fill the week slot by slot, Monday morning to Sunday evening.

    For each slot, pick an eligible person: someone whose main role this is,
    who already works this shift type (so mornings stay mornings and nobody
    flips from a late shift to an early one), with the fewest hours so far,
    then the lowest rate. First without bending any soft rule, then allowing
    soft ones. A slot is left short rather than break a hard rule.
    """
    roster = empty_roster() if locked is None else {k: {r: list(v) for r, v in slot.items()}
                                                    for k, slot in locked.items()}
    order = [(d, sh, r) for d in DAYS for sh in SHIFTS for r in ROLES]
    for allow_soft in (False, True):
        for day, shift, role in order:
            while len(roster[(day, shift)][role]) < needed(day, shift)[role]:
                cands = [pid for pid, p in people.items() if role in p.roles
                         and _fits(roster, people, pid, day, shift, role, allow_soft)]
                if not cands:
                    break

                def key(pid: str) -> tuple:
                    mine = shifts_of(roster, pid)
                    other_type = sum(1 for _, x in mine if x != shift)
                    return (people[pid].roles[0] != role, other_type, len(mine), people[pid].rate)
                roster[(day, shift)][role].append(min(cands, key=key))
    _repair(roster, people)
    return roster


def _repair(roster: Roster, people: dict[str, Person]) -> None:
    """Close remaining gaps with one swap where possible.

    For an open slot, find someone eligible who works the other shift that
    day, move them, and backfill their old slot with someone else, as long as
    neither move breaks a hard rule or a preference they haven't agreed to.
    """
    for g in gaps(roster):
        day, shift, role = g["day"], g["shift"], g["role"]
        other = next(s for s in SHIFTS if s != shift)
        for _ in range(g["short"]):
            done = False
            for pid, p in people.items():
                if role not in p.roles:
                    continue
                old_role = next((r for r in ROLES if pid in roster[(day, other)][r]), None)
                if old_role is None:
                    continue
                roster[(day, other)][old_role].remove(pid)
                if _fits(roster, people, pid, day, shift, role, allow_soft=False):
                    roster[(day, shift)][role].append(pid)
                    backfill = [q for q, qp in people.items() if old_role in qp.roles
                                and _fits(roster, people, q, day, other, old_role, allow_soft=False)]
                    if backfill:
                        roster[(day, other)][old_role].append(min(backfill, key=lambda q: people[q].rate))
                        done = True
                        break
                    roster[(day, shift)][role].remove(pid)
                roster[(day, other)][old_role].append(pid)
            if not done:
                break


def cost(roster: Roster, people: dict[str, Person]) -> int:
    total = 0
    for (d, s), slot in roster.items():
        for ids in slot.values():
            for pid in ids:
                total += people[pid].rate * SHIFT_HOURS
    return round(total)


def diff(before: Roster, after: Roster, people: dict[str, Person]) -> list[str]:
    out = []
    for key in before:
        d, s = key
        for role in ROLES:
            gone = set(before[key][role]) - set(after[key][role])
            added = set(after[key][role]) - set(before[key][role])
            for pid in sorted(gone):
                out.append(f"{d} {SHIFTS[s][0].lower()} {role}: {people[pid].name} off")
            for pid in sorted(added):
                out.append(f"{d} {SHIFTS[s][0].lower()} {role}: {people[pid].name} on")
    return out
