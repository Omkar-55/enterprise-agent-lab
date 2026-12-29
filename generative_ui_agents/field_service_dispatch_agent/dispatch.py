"""Field service dispatch for building maintenance: who goes where, in what order, and which SLAs hold.

All data is made up. The planner is plain code: jobs in order of SLA deadline,
each to the qualified technician who can arrive soonest, with travel between
zones and a depot stop when the van doesn't carry the part. The model only
reads the dispatcher's messages ("Ravi is off sick", "new P1, lift stuck at
Prestige Tower, Hebbal").
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

DAY_START = 8 * 60
DEPOT = "Jayanagar"
DEPOT_STOP = 20  # minutes at the depot to pick up a part
ZONES = ["Whitefield", "Koramangala", "Hebbal", "Electronic City", "Jayanagar", "Yeshwanthpur"]
_T = {  # minutes by van, mid-morning traffic
    ("Whitefield", "Koramangala"): 45, ("Whitefield", "Hebbal"): 50, ("Whitefield", "Electronic City"): 60,
    ("Whitefield", "Jayanagar"): 55, ("Whitefield", "Yeshwanthpur"): 65, ("Koramangala", "Hebbal"): 45,
    ("Koramangala", "Electronic City"): 35, ("Koramangala", "Jayanagar"): 20, ("Koramangala", "Yeshwanthpur"): 45,
    ("Hebbal", "Electronic City"): 70, ("Hebbal", "Jayanagar"): 50, ("Hebbal", "Yeshwanthpur"): 25,
    ("Electronic City", "Jayanagar"): 35, ("Electronic City", "Yeshwanthpur"): 65, ("Jayanagar", "Yeshwanthpur"): 40,
}
SLA_MIN = {"P0": 60, "P1": 4 * 60, "P2": 8 * 60, "P3": 24 * 60}  # P0: someone trapped or at risk
SKILLS = {"lift": "Lift", "hvac": "HVAC", "electrical": "Electrical", "fire": "Fire safety"}


def travel(a: str, b: str) -> int:
    return 0 if a == b else _T.get((a, b)) or _T[(b, a)]


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


@dataclass
class Tech:
    id: str
    name: str
    skills: set
    start_zone: str
    shift_end: int
    van_parts: set
    on_shift: bool = True


@dataclass
class Job:
    id: str
    customer: str
    site: str
    zone: str
    skill: str
    priority: str
    opened: int  # minutes since midnight
    duration: int
    part: str = ""
    tier: str = "Silver"
    note: str = ""
    locked_to: str = ""  # a dispatcher's choice the planner must keep

    @property
    def due(self) -> int:
        return self.opened + SLA_MIN[self.priority]


@dataclass
class Stop:
    job: str
    tech: str
    arrive: int
    finish: int
    travel: int
    depot: bool


@dataclass
class Plan:
    stops: list[Stop] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)


def techs() -> list[Tech]:
    return [
        Tech("ravi", "Ravi Kumar", {"lift", "electrical"}, "Hebbal", 18 * 60, {"door-sensor", "contactor"}),
        Tech("sana", "Sana Sheikh", {"hvac", "electrical"}, "Koramangala", 18 * 60, {"capacitor", "contactor"}),
        Tech("joseph", "Joseph D'Souza", {"lift"}, "Whitefield", 17 * 60, {"door-sensor"}),
        Tech("priya", "Priya Nair", {"fire", "electrical"}, "Jayanagar", 18 * 60, {"smoke-head", "contactor"}),
        Tech("arun", "Arun Gowda", {"hvac"}, "Electronic City", 19 * 60, {"capacitor"}),
        Tech("farah", "Farah Khan", {"lift", "hvac"}, "Yeshwanthpur", 17 * 60 + 30, {"door-sensor", "capacitor"}),
    ]


def jobs() -> list[Job]:
    return [
        Job("WO-5101", "Tech Park One", "Tower B", "Whitefield", "hvac", "P2", 7 * 60 + 30, 90, "compressor", "Gold",
            "Floor 6 AHU tripping"),
        Job("WO-5102", "Lakeview Hospital", "OPD block", "Koramangala", "electrical", "P1", 7 * 60 + 50, 60, "",
            "Gold", "Partial power loss in OPD"),
        Job("WO-5103", "Manyata Offices", "Block K", "Hebbal", "lift", "P2", 7 * 60, 75, "door-sensor", "Silver",
            "Lift 3 door not closing"),
        Job("WO-5104", "Forum Residences", "Tower 2", "Koramangala", "lift", "P3", 6 * 60, 60, "", "Silver",
            "Annual lift inspection"),
        Job("WO-5105", "Infocity Campus", "Food court", "Electronic City", "hvac", "P2", 8 * 60, 120, "capacitor",
            "Silver", "Chiller noise"),
        Job("WO-5106", "Metro Mall", "Basement", "Yeshwanthpur", "fire", "P1", 8 * 60, 45, "smoke-head", "Gold",
            "Smoke detector fault, fire panel in alarm"),
        Job("WO-5107", "Greenwood School", "Main block", "Jayanagar", "electrical", "P3", 7 * 60, 90, "", "Silver",
            "Classroom lights flickering"),
        Job("WO-5108", "Orion Business Park", "Tower A", "Whitefield", "lift", "P2", 8 * 60 + 15, 60, "", "Gold",
            "Lift 1 levelling error"),
        Job("WO-5109", "Sapphire Hotel", "Kitchen", "Hebbal", "hvac", "P2", 8 * 60 + 10, 60, "", "Gold",
            "Exhaust fan down"),
        Job("WO-5110", "Brigade Plaza", "Tower C", "Jayanagar", "fire", "P3", 6 * 60 + 30, 120, "", "Silver",
            "Quarterly sprinkler check"),
    ]


def _try(t: Tech, job: Job, at: str, free: int) -> tuple[int, int, int, bool] | None:
    """Arrival, finish and travel minutes if t takes job next, or None if it doesn't fit the shift."""
    if not t.on_shift or job.skill not in t.skills:
        return None
    depot = bool(job.part) and job.part not in t.van_parts
    drive = (travel(at, DEPOT) + DEPOT_STOP + travel(DEPOT, job.zone)) if depot else travel(at, job.zone)
    arrive = max(free, DAY_START) + drive
    finish = arrive + job.duration
    if finish > t.shift_end:
        return None
    return arrive, finish, drive, depot


def plan(ts: list[Tech], js: list[Job], now: int = DAY_START, fixed: list[Stop] | None = None) -> Plan:
    """Jobs by SLA deadline (Gold first on a tie), each to the technician who can arrive soonest.

    `fixed` are stops already started (arrived before `now`); they stay as they are, and each technician
    carries on from where their last fixed stop ends. A job locked to a technician by the dispatcher goes
    to them if it fits; otherwise it is unassigned and the dispatcher sees why, instead of the planner
    quietly moving it.
    """
    fixed = fixed or []
    p = Plan(stops=list(fixed))
    where = {t.id: t.start_zone for t in ts}
    free = {t.id: max(now, DAY_START) for t in ts}
    zone = {j.id: j.zone for j in js}
    for s in sorted(fixed, key=lambda s: s.finish):
        where[s.tech], free[s.tech] = zone[s.job], max(free[s.tech], s.finish)
    done = {s.job for s in fixed}
    order = sorted((j for j in js if j.id not in done), key=lambda j: (j.due, j.tier != "Gold", j.opened))
    for j in order:
        options = []
        for t in ts:
            if j.locked_to and t.id != j.locked_to:
                continue
            r = _try(t, j, where[t.id], free[t.id])
            if r:
                arrive, finish, drive, depot = r
                late = max(0, arrive - j.due)
                options.append((late, arrive, drive, t.id, finish, depot))
        if not options:
            p.unassigned.append(j.id)
            continue
        late, arrive, drive, tid, finish, depot = min(options)
        p.stops.append(Stop(j.id, tid, arrive, finish, drive, depot))
        where[tid], free[tid] = j.zone, finish
    return p


def started(p: Plan, now: int) -> list[Stop]:
    """Stops a technician reached before `now`; a re-plan doesn't move them."""
    return [s for s in p.stops if s.arrive < now]


def eligible(ts: list[Tech], job: Job) -> list[str]:
    return [t.id for t in ts if t.on_shift and job.skill in t.skills]


def sla(job: Job, stop: Stop | None) -> str:
    if stop is None:
        return "unassigned"
    if stop.arrive > job.due:
        return "missed"
    if stop.arrive > job.due - min(45, SLA_MIN[job.priority] // 4):  # less than a quarter of the SLA left
        return "at risk"
    return "ok"


def summary(ts: list[Tech], js: list[Job], p: Plan) -> dict:
    by = {s.job: s for s in p.stops}
    states = [sla(j, by.get(j.id)) for j in js]
    return {"jobs": len(js), "missed": states.count("missed"), "risk": states.count("at risk"),
            "unassigned": states.count("unassigned"), "on_shift": sum(t.on_shift for t in ts),
            "drive": sum(s.travel for s in p.stops)}


def diff(before: Plan, after: Plan) -> list[str]:
    """What changed for whom, in words a dispatcher can read out."""
    b = {s.job: s for s in before.stops}
    out = []
    for s in after.stops:
        old = b.get(s.job)
        if old is None:
            out.append(f"{s.job} now assigned to {s.tech}, arriving {hhmm(s.arrive)}")
        elif old.tech != s.tech:
            out.append(f"{s.job} moves from {old.tech} to {s.tech}, arriving {hhmm(s.arrive)}")
        elif abs(old.arrive - s.arrive) >= 15:
            out.append(f"{s.job} with {s.tech} moves from {hhmm(old.arrive)} to {hhmm(s.arrive)}")
    for j in after.unassigned:
        if j not in before.unassigned:
            out.append(f"{j} can't be covered today")
    return out


def clone(x):
    return copy.deepcopy(x)
