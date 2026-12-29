"""Quarterly roadmap planning for a B2B product: signals in, a plan that fits team capacity out.

All products, accounts and numbers are invented. The product is a field-service app
(technicians on mobile, dispatchers on web). Plain code, the same answer every run:

  * Raw requests from support tickets, sales calls and interviews are grouped into backlog
    items by tag, so ten people asking for "offline" count once, with ten pieces of evidence.
  * Score = RICE: reach (accounts affected) x impact (0.5 to 3) x confidence (0.5 to 1) / effort
    (engineer-weeks). In "revenue" mode the score is also weighted by the ARR of the asking accounts.
  * The plan takes pinned items first, then the highest scores, as long as the owning team has
    capacity left and every dependency is in the plan too (a dependency's effort counts).
  * Capacity per team = engineers x 12 weeks x 0.7 (the rest goes to bugs, support and on-call).
"""

from __future__ import annotations

from dataclasses import dataclass, field

QUARTER = "Q1 2027"
WEEKS, FOCUS = 12, 0.7
TEAMS = {"Mobile": 3, "Web": 3, "Platform": 2}  # engineers


@dataclass
class Item:
    id: str
    title: str
    team: str
    effort: int  # engineer-weeks
    reach: int  # accounts affected
    impact: float
    confidence: float
    arr: int  # ARR of the accounts asking, in ₹ lakh
    tag: str
    depends: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)  # how people refer to it


BACKLOG = [
    Item("R1", "Offline mode for technicians", "Mobile", 10, 42, 3, 0.8, 310, "offline", [], ["offline", "no network", "no signal"]),
    Item("R2", "Single sign-on (SAML)", "Platform", 8, 9, 2, 1.0, 420, "sso", [], ["sso", "single sign-on", "saml", "okta"]),
    Item("R3", "Route optimisation for dispatchers", "Web", 12, 30, 2, 0.5, 180, "routes", ["R8"], ["route", "routing", "optimisation", "optimization"]),
    Item("R4", "Photo proof of work with timestamps", "Mobile", 4, 35, 1, 1.0, 120, "photos", [], ["photo", "proof of work", "picture"]),
    Item("R5", "Customer self-booking portal", "Web", 9, 18, 2, 0.8, 150, "booking", ["R7"], ["self-booking", "booking portal", "book online"]),
    Item("R6", "Parts inventory sync with ERP", "Platform", 8, 14, 2, 0.8, 260, "erp", [], ["erp", "inventory", "parts sync"]),
    Item("R7", "Public API v2", "Platform", 7, 20, 1, 0.8, 200, "api", [], ["api", "integration"]),
    Item("R8", "Live technician location", "Mobile", 5, 25, 1, 0.8, 90, "location", [], ["location", "gps", "where is my technician"]),
    Item("R9", "Audit log export", "Platform", 3, 7, 1, 1.0, 380, "audit", [], ["audit", "audit log", "compliance export"]),
    Item("R10", "Dispatcher dashboard redesign", "Web", 8, 40, 0.5, 0.8, 60, "dashboard", [], ["dashboard", "redesign"]),
    Item("R11", "SLA breach alerts", "Web", 3, 28, 2, 1.0, 140, "sla", [], ["sla", "breach", "alerts"]),
    Item("R12", "Hindi and Tamil in the mobile app", "Mobile", 6, 16, 2, 0.8, 70, "languages", [], ["hindi", "tamil", "language", "localisation"]),
    Item("R13", "Digital signature on job completion", "Mobile", 3, 22, 1, 1.0, 80, "signature", [], ["signature", "sign off", "e-sign"]),
    Item("R14", "Recurring maintenance schedules", "Web", 6, 19, 2, 0.8, 170, "recurring", [], ["recurring", "preventive", "schedule"]),
]
BY_ID = {i.id: i for i in BACKLOG}

# Raw signals before grouping: (source, account, tag, quote)
SIGNALS = [
    ("Support", "Metro Lifts", "offline", "Technicians in basements lose signal and can't close jobs"),
    ("Support", "Coolbreeze HVAC", "offline", "App freezes in the lift shaft; we re-enter everything later"),
    ("Sales call", "Shield Fire Safety", "offline", "Deal blocker: their sites are underground car parks"),
    ("Interview", "Aqua Pumps", "offline", "We print job sheets because the app needs network"),
    ("Sales call", "Northwind Facilities", "sso", "Security review requires SAML with Okta before signing"),
    ("Sales call", "Crescent Hospitals", "sso", "IT won't approve another password"),
    ("Support", "Metro Lifts", "photos", "Customers dispute visits; we need photo proof"),
    ("Interview", "Brightspark Electricals", "photos", "Photos with time and place would end arguments"),
    ("Sales call", "Crescent Hospitals", "audit", "Need an exportable audit log for NABH audits"),
    ("Support", "Coolbreeze HVAC", "sla", "We find out about missed SLAs from angry customers"),
    ("Interview", "Northwind Facilities", "sla", "Alert me 30 minutes before a breach, not after"),
    ("Sales call", "Aqua Pumps", "erp", "Parts used should flow to our ERP without re-typing"),
    ("Support", "Shield Fire Safety", "recurring", "Quarterly inspections are created by hand every time"),
    ("Interview", "Brightspark Electricals", "languages", "Half my technicians read Tamil better than English"),
    ("Support", "Metro Lifts", "signature", "Customers want to sign on the phone, not paper"),
    ("Sales call", "Greenleaf Pest Control", "routes", "Dispatchers plan routes on paper maps"),
    ("Support", "Greenleaf Pest Control", "location", "Customers keep calling to ask where the technician is"),
    ("Interview", "Coolbreeze HVAC", "dashboard", "The dashboard is cluttered but we get by"),
    ("Sales call", "Northwind Facilities", "api", "Need an API to push jobs from our CAFM tool"),
    ("Support", "Aqua Pumps", "booking", "Customers want to book their own service slot"),
]


@dataclass
class Settings:
    engineers: dict = field(default_factory=lambda: dict(TEAMS))
    pinned: list = field(default_factory=list)
    dropped: list = field(default_factory=list)
    mode: str = "rice"  # rice | revenue

    def capacity(self, team: str) -> float:
        return round(self.engineers[team] * WEEKS * FOCUS, 1)


def score(i: Item, mode: str = "rice") -> float:
    s = i.reach * i.impact * i.confidence / i.effort
    if mode == "revenue":
        top = max(x.arr for x in BACKLOG)
        s *= 1 + i.arr / top
    return round(s, 1)


def _closure(i: Item) -> list[Item]:
    out, todo = [], [i]
    while todo:
        x = todo.pop()
        if x not in out:
            out.append(x)
            todo += [BY_ID[d] for d in x.depends]
    return out


@dataclass
class Plan:
    included: list[str]
    reasons: dict[str, str]  # why an item is out
    used: dict[str, float]
    problems: list[str]


def plan(s: Settings) -> Plan:
    used = {t: 0.0 for t in TEAMS}
    inc: list[str] = []
    reasons: dict[str, str] = {}
    problems: list[str] = []

    def fits(group: list[Item]) -> str:
        need: dict[str, float] = {}
        for x in group:
            if x.id not in inc:
                need[x.team] = need.get(x.team, 0) + x.effort
        for t, n in need.items():
            if used[t] + n > s.capacity(t) + 1e-9:
                return f"{t} has {s.capacity(t) - used[t]:g} of {s.capacity(t):g} weeks left; this needs {n:g}"
        return ""

    def take(group: list[Item]) -> None:
        for x in group:
            if x.id not in inc:
                inc.append(x.id)
                used[x.team] += x.effort

    order = [BY_ID[p] for p in s.pinned] + sorted((i for i in BACKLOG if i.id not in s.pinned),
                                                   key=lambda i: -score(i, s.mode))
    for i in order:
        if i.id in inc:
            continue
        if i.id in s.dropped:
            reasons[i.id] = "Deferred by you"
            continue
        group = _closure(i)
        blocked = [d.id for d in group if d.id in s.dropped and d.id != i.id]
        if blocked:
            reasons[i.id] = f"Needs {', '.join(BY_ID[b].title for b in blocked)}, which you deferred"
            continue
        why = fits(group)
        if why:
            reasons[i.id] = ("Pinned, but doesn't fit: " if i.id in s.pinned else "Doesn't fit: ") + why
            if i.id in s.pinned:
                problems.append(f"{i.title} is pinned but doesn't fit: {why}.")
            continue
        take(group)
    return Plan(inc, reasons, used, problems)


def diff(before: Plan | None, after: Plan) -> list[str]:
    if before is None:
        return []
    added = [i for i in after.included if i not in before.included]
    removed = [i for i in before.included if i not in after.included]
    return ([f"Added: {BY_ID[i].title}" for i in added] +
            [f"Bumped: {BY_ID[i].title} ({after.reasons.get(i, 'out')})" for i in removed])
