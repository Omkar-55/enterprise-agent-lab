"""Simulated production signals and the incident logic that reads them.

Everything that decides something lives here, in code: which alerts belong
together, which service is the likely cause, how severe it is, what the
runbook says, and when the incident can be closed. The model only writes
one sentence of customer impact for the status page (see comms.py).

Time is in minutes since the first signal. The scenario (all invented):

    min 3   payments-gateway v2.14 deployed
    min 5+  payments-gateway 5xx errors climb
    min 6+  checkout-api returns 502s (it calls payments-gateway)
    min 8   search-api p95 latency blip (unrelated, recovers)
    min 20  inventory-sync lag warning (unrelated, internal)

If nobody rolls back, the payment error rate keeps rising and the incident
crosses into SEV1. After a rollback the error rate falls back to normal.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Who calls whom. An error in a dependency shows up in its callers.
DEPENDS_ON = {
    "checkout-api": ["payments-gateway", "inventory-sync", "orders-db", "auth-service", "notifications"],
    "payments-gateway": [],
    "search-api": [],
    "inventory-sync": [],
    "orders-db": [],
    "auth-service": [],
    "notifications": [],
    "cdn": [],
    "mobile-app": ["checkout-api", "search-api", "auth-service", "cdn"],
}
CUSTOMER_FACING = {"checkout-api", "payments-gateway", "search-api", "mobile-app", "auth-service", "cdn"}
OWNERS = {"payments-gateway": "Payments team", "checkout-api": "Checkout team",
          "search-api": "Search team", "inventory-sync": "Supply team"}

DEPLOYS = [{"minute": 3, "service": "payments-gateway", "version": "v2.14", "previous": "v2.13",
            "change": "Retry policy for the card network client"}]

BASELINE_ERROR = 0.3  # percent


def clock(minute: int) -> str:
    """Minutes since the first signal, shown as a wall clock from 14:00."""
    return f"{14 + minute // 60:02d}:{minute % 60:02d}"


@dataclass
class Alert:
    id: str
    minute: int
    service: str
    signal: str  # "errors" | "latency" | "lag"
    text: str
    clears_at: int | None = None  # minute the alert resolves on its own


ALERTS = [
    Alert("AL-101", 5, "payments-gateway", "errors", "5xx rate above 2% for 2 minutes"),
    Alert("AL-102", 6, "checkout-api", "errors", "502 Bad Gateway above 1%"),
    Alert("AL-103", 7, "mobile-app", "errors", "Order placement failures above 1%"),
    Alert("AL-104", 8, "search-api", "latency", "p95 latency above 800 ms", clears_at=13),
    Alert("AL-105", 20, "inventory-sync", "lag", "Stock sync lag above 5 minutes", clears_at=31),
]


def error_rate(minute: int, rollback_at: int | None) -> float:
    """Payment 5xx rate (percent) at a minute, given when a rollback finished."""
    if minute < 5:
        return BASELINE_ERROR
    rising = min(4.0 + 0.6 * (minute - 5), 18.0)
    if rollback_at is None or minute <= rollback_at:
        return round(rising, 1)
    at_rollback = min(4.0 + 0.6 * (rollback_at - 5), 18.0)
    decay = max(0.0, 1 - (minute - rollback_at) / 8)
    return round(max(BASELINE_ERROR, BASELINE_ERROR + (at_rollback - BASELINE_ERROR) * decay), 1)


def visible_alerts(minute: int, rollback_at: int | None) -> list[dict]:
    out = []
    for a in ALERTS:
        if a.minute > minute:
            continue
        cleared = a.clears_at is not None and minute >= a.clears_at
        if a.signal == "errors" and error_rate(minute, rollback_at) < 1.0:
            cleared = True
        out.append({"id": a.id, "minute": a.minute, "service": a.service, "signal": a.signal,
                    "text": a.text, "state": "cleared" if cleared else "firing"})
    return out


# --------------------------------------------------------------- correlation
def _related(a: str, b: str, deps: dict | None = None) -> bool:
    """True if one service calls the other, directly or through others."""
    return a == b or b in _all_deps(a, deps) or a in _all_deps(b, deps)


@dataclass
class Cluster:
    id: str
    alerts: list[dict] = field(default_factory=list)
    suspect: str = ""
    evidence: list[str] = field(default_factory=list)

    @property
    def services(self) -> list[str]:
        return sorted({a["service"] for a in self.alerts})


def correlate(alerts: list[dict], window: int = 10, deps: dict | None = None,
              deploys: list[dict] | None = None) -> list[Cluster]:
    """Group alerts that are close in time and on services that call each other.

    An alert joins a group when its service is connected to the group's first
    service (one calls the other, directly or not) and it fired within
    `window` minutes of an alert already in the group. Two callers of
    different services (say, search and payments) stay apart.

    The suspect is the service the others in the group depend on. A deploy up
    to 30 minutes before the first alert is evidence, and it makes its service
    the suspect only if nothing else in the group is deeper in the call chain:
    a deploy to a caller doesn't explain a failure in what it calls.
    """
    deps = DEPENDS_ON if deps is None else deps
    deploys = DEPLOYS if deploys is None else deploys
    clusters: list[Cluster] = []
    for a in sorted(alerts, key=lambda x: x["minute"]):
        home = next((c for c in clusters
                     if _related(a["service"], c.alerts[0]["service"], deps)
                     and any(a["minute"] - x["minute"] <= window for x in c.alerts)), None)
        if home is None:
            home = Cluster(id=f"C{len(clusters) + 1}")
            clusters.append(home)
        home.alerts.append(a)
    clusters = _merge_shared_callers(clusters, window, deps)
    for c in clusters:
        svcs = c.services
        first = min(c.alerts, key=lambda x: x["minute"])
        deepest = [s for s in svcs if any(s in _all_deps(o, deps) for o in svcs if o != s)]
        deepest = [s for s in deepest if not (_all_deps(s, deps) & set(svcs))]
        first_seen = {s: min(a["minute"] for a in c.alerts if a["service"] == s) for s in svcs}
        deepest.sort(key=lambda s: first_seen[s])  # two failing dependencies: the one that failed first
        c.suspect = deepest[0] if deepest else first["service"]
        siblings = [s for s in deepest[1:] if s != c.suspect]
        if siblings:
            c.evidence.append(f"{', '.join(siblings)} also failed, and it shares a caller with {c.suspect}; "
                              "look for a shared cause (network, host, credentials) as well")
        if c.suspect == first["service"]:
            c.evidence.append(f"{c.suspect} alerted first")
        if deepest:
            callers = [s for s in svcs if s != c.suspect]
            c.evidence.append(f"{', '.join(callers)} call {c.suspect} and failed after it")
        for d in deploys:
            if d["service"] in svcs and 0 <= first["minute"] - d["minute"] <= 30:
                lag = first["minute"] - d["minute"]
                if d["service"] == c.suspect or not deepest:
                    c.evidence.append(f"{d['service']} {d['version']} deployed {lag} min before the first alert "
                                      f"({d['change']})")
                    c.suspect = d["service"]
                else:
                    c.evidence.append(f"{d['service']} {d['version']} also deployed {lag} min before, but it calls "
                                      f"{c.suspect}, so it's less likely the cause")
    return clusters


def _merge_shared_callers(clusters: list[Cluster], window: int, deps: dict) -> list[Cluster]:
    """Merge a group into another when a caller in that other group started failing after this one did.

    Grouping by "connected to the group's first service" keeps unrelated problems apart, but two
    dependencies of one caller (orders database, then payments, then checkout) land in separate groups
    because they don't call each other. They belong together when the caller failed at or after the
    dependency did, within the window. A caller that failed before a dependency (the app, then search)
    stays apart: the dependency can't explain it.
    """
    merged = True
    while merged:
        merged = False
        for g in clusters:
            for h in clusters:
                if g is h:
                    continue
                head = min(h.alerts, key=lambda x: x["minute"])
                callers = [a for a in g.alerts if head["service"] in _all_deps(a["service"], deps)]
                if any(0 <= a["minute"] - head["minute"] <= window for a in callers):
                    g.alerts = sorted(g.alerts + h.alerts, key=lambda x: x["minute"])
                    clusters = [c for c in clusters if c is not h]
                    merged = True
                    break
            if merged:
                break
    for i, c in enumerate(sorted(clusters, key=lambda c: c.alerts[0]["minute"]), 1):
        c.id = f"C{i}"
    return sorted(clusters, key=lambda c: c.id)


def _all_deps(x: str, deps: dict | None = None) -> set[str]:
    deps = DEPENDS_ON if deps is None else deps
    out: set[str] = set()
    stack = list(deps.get(x, []))
    while stack:
        d = stack.pop()
        if d not in out:
            out.add(d)
            stack.extend(deps.get(d, []))
    return out


# ------------------------------------------------------------------ severity
def severity(cluster: Cluster, minute: int, rollback_at: int | None) -> tuple[str, str]:
    """(SEV level, reason) from a fixed matrix, so on-call never argues about it."""
    firing = [a for a in cluster.alerts if a["state"] == "firing"]
    facing = [a for a in firing if a["service"] in CUSTOMER_FACING]
    if not firing:
        return "SEV4", "All alerts in this group have cleared."
    if any(a["signal"] == "errors" for a in facing) and "payments-gateway" in cluster.services:
        rate = error_rate(minute, rollback_at)
        if rate >= 10:
            return "SEV1", f"Payments failing at {rate}% (SEV1 at 10% or more)."
        return "SEV2", f"Payments failing at {rate}%; customers see failed orders."
    if facing:
        return "SEV3", "Customer-facing service degraded, no failed transactions."
    return "SEV3", "Internal service degraded; no direct customer impact."


# ------------------------------------------------------------------- runbook
@dataclass
class RunbookStep:
    id: str
    title: str
    kind: str  # "check" (agent verifies from data) | "action" (a person does it) | "risky" (typed confirmation)
    state: str = "todo"  # todo | done
    finding: str = ""


def runbook(service: str) -> list[RunbookStep]:
    if service == "payments-gateway":
        return [
            RunbookStep("dash", "Check payments dashboard: error rate and card network status", "check"),
            RunbookStep("deploy", "Compare against the last deploy", "check"),
            RunbookStep("network", "Confirm the card network is healthy (call the provider desk)", "action"),
            RunbookStep("rollback", "Roll back payments-gateway to the previous version", "risky"),
            RunbookStep("verify", "Verify error rate below 1% for 5 minutes", "check"),
        ]
    return [
        RunbookStep("dash", f"Check {service} dashboard", "check"),
        RunbookStep("verify", "Verify the alert has cleared", "check"),
    ]


def run_checks(steps: list[RunbookStep], service: str, minute: int, rollback_at: int | None) -> None:
    """The agent does the read-only steps itself and writes what it found."""
    for s in steps:
        if s.kind != "check" or s.state == "done" and s.id != "verify":
            continue
        if s.id == "dash":
            s.state, s.finding = "done", f"Error rate {error_rate(minute, rollback_at)}% (normal is {BASELINE_ERROR}%)"
        elif s.id == "deploy":
            d = next((d for d in DEPLOYS if d["service"] == service), None)
            s.state = "done"
            s.finding = (f"{d['version']} went out at {clock(d['minute'])}: {d['change']}" if d
                         else "No deploy in the last 30 minutes")
        elif s.id == "verify":
            healthy_since = _healthy_since(minute, rollback_at)
            if healthy_since is not None and minute - healthy_since >= 5:
                s.state, s.finding = "done", f"Below 1% since minute {healthy_since}"
            else:
                s.state = "todo"
                s.finding = ("Not yet below 1%" if healthy_since is None
                             else f"Below 1% since minute {healthy_since}; needs 5 minutes")


def _healthy_since(minute: int, rollback_at: int | None) -> int | None:
    if error_rate(minute, rollback_at) >= 1.0:
        return None
    m = minute
    while m > 0 and error_rate(m - 1, rollback_at) < 1.0:
        m -= 1
    return m


def can_resolve(steps: list[RunbookStep], postmortem_owner: str) -> list[str]:
    problems = []
    if any(s.id == "verify" and s.state != "done" for s in steps):
        problems.append("Error rate hasn't been below 1% for 5 minutes yet.")
    if not postmortem_owner.strip():
        problems.append("Name a postmortem owner.")
    return problems
