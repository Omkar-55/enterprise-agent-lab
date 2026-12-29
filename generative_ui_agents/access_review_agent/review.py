"""Quarterly user access review for finance systems. All data is made up.

Code makes every recommendation: leavers lose everything, movers lose what
their new role doesn't need, access unused for 90 days goes, and pairs of
entitlements that let one person both create and approve the same money
(segregation of duties) are flagged. The reviewer decides. Keeping both
sides of a conflict needs a documented compensating control.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

TODAY = date(2026, 12, 29)
DUE = date(2027, 1, 8)
DORMANT_DAYS = 90
CAMPAIGN = "Q4 2026 finance systems access review"
REVIEWER = "Neha Kapoor"

ENTITLEMENTS = {  # id: (app, name, privileged)
    "erp_ap_clerk": ("ERP", "AP invoice entry", False),
    "erp_ap_approve": ("ERP", "AP invoice approval", True),
    "erp_vendor_edit": ("ERP", "Vendor master edit", True),
    "erp_gl_post": ("ERP", "GL journal posting", False),
    "erp_gl_approve": ("ERP", "GL journal approval", True),
    "treasury_release": ("Treasury", "Payment release", True),
    "payroll_run": ("Payroll", "Payroll run", True),
    "payroll_view": ("Payroll", "Payroll reports", False),
    "bi_viewer": ("BI", "Finance dashboards", False),
}
SOD = [  # (a, b, risk in plain words, compensating control the reviewer can attach)
    ("erp_vendor_edit", "erp_ap_approve", "could add a vendor and approve its invoices",
     "Monthly report of vendor changes reviewed by the financial controller"),
    ("erp_gl_post", "erp_gl_approve", "could post a journal and approve it",
     "System block on approving your own journals, plus a weekly sample by internal audit"),
    ("erp_ap_clerk", "treasury_release", "could enter an invoice and release its payment",
     "Payments above ₹5 lakh need a second releaser"),
    ("erp_vendor_edit", "payroll_run", "could change bank details and run the payroll that pays them",
     "Bank detail changes held 48 hours and confirmed by call-back"),
]
ROLE_NEEDS = {  # what each role is expected to have
    "AP analyst": {"erp_ap_clerk", "bi_viewer"},
    "AP lead": {"erp_ap_clerk", "erp_ap_approve", "bi_viewer"},
    "GL accountant": {"erp_gl_post", "bi_viewer"},
    "Controller": {"erp_gl_approve", "erp_ap_approve", "bi_viewer", "payroll_view"},
    "Treasury analyst": {"treasury_release", "bi_viewer"},
    "Payroll specialist": {"payroll_run", "payroll_view"},
    "Vendor master admin": {"erp_vendor_edit", "bi_viewer"},
    "Subsidiary finance lead": {"erp_ap_clerk", "treasury_release", "bi_viewer"},  # a one-person team
}


@dataclass
class Grant:
    ent: str
    last_used: date | None
    granted: date
    via: str  # role | ad hoc
    decision: str = ""  # keep | revoke | keep_control
    control: str = ""


@dataclass
class User:
    id: str
    name: str
    role: str
    status: str  # active | left | moved
    note: str
    grants: list[Grant] = field(default_factory=list)


def d(s: str) -> date:
    return date.fromisoformat(s)


def users() -> list[User]:
    g = Grant
    return [
        User("kiran", "Kiran Rao", "AP lead", "active", "", [
            g("erp_ap_clerk", d("2026-12-23"), d("2023-04-01"), "role"),
            g("erp_ap_approve", d("2026-12-22"), d("2024-07-01"), "role"),
            g("erp_vendor_edit", d("2026-11-30"), d("2025-02-10"), "ad hoc"),
            g("bi_viewer", d("2026-12-26"), d("2023-04-01"), "role")]),
        User("deepa", "Deepa Menon", "GL accountant", "active", "", [
            g("erp_gl_post", d("2026-12-24"), d("2022-09-01"), "role"),
            g("erp_gl_approve", d("2026-12-18"), d("2025-10-01"), "ad hoc"),
            g("bi_viewer", d("2026-12-20"), d("2022-09-01"), "role")]),
        User("sameer", "Sameer Joshi", "AP analyst", "left", "Left on 30 Nov 2026", [
            g("erp_ap_clerk", d("2026-11-28"), d("2024-01-15"), "role"),
            g("bi_viewer", d("2026-11-27"), d("2024-01-15"), "role")]),
        User("lata", "Lata Krishnan", "Payroll specialist", "moved", "Moved from Treasury on 1 Oct 2026", [
            g("payroll_run", d("2026-12-26"), d("2026-10-01"), "role"),
            g("payroll_view", d("2026-12-26"), d("2026-10-01"), "role"),
            g("treasury_release", d("2026-09-28"), d("2023-06-01"), "role")]),
        User("arvind", "Arvind Shetty", "Treasury analyst", "active", "", [
            g("treasury_release", d("2026-12-27"), d("2024-03-01"), "role"),
            g("erp_ap_clerk", d("2026-08-14"), d("2025-05-20"), "ad hoc"),
            g("bi_viewer", d("2026-12-27"), d("2024-03-01"), "role")]),
        User("fatima", "Fatima Sheikh", "Controller", "active", "", [
            g("erp_gl_approve", d("2026-12-24"), d("2021-11-01"), "role"),
            g("erp_ap_approve", d("2026-12-19"), d("2021-11-01"), "role"),
            g("payroll_view", d("2026-12-01"), d("2021-11-01"), "role"),
            g("bi_viewer", d("2026-12-28"), d("2021-11-01"), "role")]),
        User("rahul", "Rahul Verma", "Vendor master admin", "active", "", [
            g("erp_vendor_edit", d("2026-12-21"), d("2024-08-01"), "role"),
            g("payroll_run", None, d("2025-12-05"), "ad hoc"),
            g("bi_viewer", d("2026-12-15"), d("2024-08-01"), "role")]),
        User("ishaan", "Ishaan Gupta", "Subsidiary finance lead", "active", "Runs finance alone for the Kochi subsidiary", [
            g("erp_ap_clerk", d("2026-12-24"), d("2025-04-01"), "role"),
            g("treasury_release", d("2026-12-24"), d("2025-04-01"), "role"),
            g("bi_viewer", d("2026-12-10"), d("2025-04-01"), "role")]),
        User("meghna", "Meghna Das", "AP analyst", "active", "", [
            g("erp_ap_clerk", d("2026-12-24"), d("2025-06-01"), "role"),
            g("bi_viewer", d("2026-07-02"), d("2025-06-01"), "role")]),
    ]


def ent_label(ent: str) -> str:
    app, name, _ = ENTITLEMENTS[ent]
    return f"{app}: {name}"


def conflicts(u: User, include_revoked: bool = False) -> list[tuple]:
    have = {g.ent for g in u.grants if include_revoked or g.decision != "revoke"}
    return [c for c in SOD if c[0] in have and c[1] in have]


def _base(u: User, g: Grant) -> tuple[str, str] | None:
    """The rules that don't depend on other grants: leaver, mover, dormant, never used."""
    if u.status == "left":
        return "revoke", f"{u.name.split()[0]} {u.note[0].lower()}{u.note[1:]}."
    if u.status == "moved" and g.ent not in ROLE_NEEDS[u.role]:
        return "revoke", f"Not needed as {u.role}; left over from the old team ({u.note[0].lower()}{u.note[1:]})."
    if g.last_used is None:
        return "revoke", "Never used since it was granted."
    idle = (TODAY - g.last_used).days
    if idle > DORMANT_DAYS:
        return "revoke", f"Not used for {idle} days (limit {DORMANT_DAYS})."
    return None


def recommend(u: User, g: Grant) -> tuple[str, str]:
    """(keep | revoke | review, reason) for one grant, from the rules alone."""
    base = _base(u, g)
    if base:
        return base
    idle = (TODAY - g.last_used).days
    for a, b, risk, _ in SOD:
        if g.ent not in (a, b):
            continue
        other = next((x for x in u.grants if x.ent == (b if g.ent == a else a)), None)
        if other is None:
            continue
        other_goes = _base(u, other) is not None or other.ent not in ROLE_NEEDS[u.role]
        if g.ent not in ROLE_NEEDS[u.role] and not _base(u, other):
            return "revoke", (f"Conflicts with {ent_label(other.ent)} (one person {risk}), and the {u.role} role "
                              "doesn't need it.")
        if other_goes:
            return "keep", f"Part of the {u.role} role. It conflicts with {ent_label(other.ent)}, which should go."
        return "review", f"Both sides of a conflict are part of the role: one person {risk}."
    if g.ent not in ROLE_NEEDS[u.role]:
        return "review", f"Not part of the {u.role} role (granted {g.via})."
    return "keep", f"Part of the {u.role} role, used {idle} day{'s' if idle != 1 else ''} ago."


def decide(u: User, ent: str, decision: str) -> str:
    """Record a reviewer decision; returns a refusal reason, or '' when accepted."""
    g = next((x for x in u.grants if x.ent == ent), None)
    if g is None:
        return "That access isn't on this person's list."
    if decision in ("keep", "keep_control") and u.status == "left":
        return f"{u.name} has left; their access can only be revoked."
    open_conflicts = [c for c in SOD if ent in c[:2]
                      and any(x.ent == (c[1] if ent == c[0] else c[0]) and x.decision not in ("revoke", "keep_control")
                              for x in u.grants)]
    if decision == "keep" and open_conflicts:
        c = open_conflicts[0]
        other = c[1] if ent == c[0] else c[0]
        return (f"Keeping this with {ent_label(other)} means one person {c[2]}. Revoke one of them, or use "
                f"Keep with control to record: {c[3]}.")
    if decision == "keep_control":
        if not open_conflicts:
            return "There's no conflict here, so no control is needed; use Keep."
        g.control = open_conflicts[0][3]
    g.decision = decision
    return ""


def progress(us: list[User]) -> dict:
    grants = [g for u in us for g in u.grants]
    return {"total": len(grants), "done": sum(bool(g.decision) for g in grants),
            "revoke": sum(g.decision == "revoke" for g in grants),
            "controls": sum(g.decision == "keep_control" for g in grants),
            "sod_open": len(unresolved_conflicts(us))}


def unresolved_conflicts(us: list[User]) -> list[str]:
    out = []
    for u in us:
        for a, b, risk, _ in conflicts(u):
            ga, gb = (next(g for g in u.grants if g.ent == e) for e in (a, b))
            if not (ga.decision == "keep_control" or gb.decision == "keep_control"):
                out.append(f"{u.name}: {ent_label(a)} with {ent_label(b)}")
    return out


def can_certify(us: list[User]) -> list[str]:
    problems = []
    left = sum(1 for u in us for g in u.grants if not g.decision)
    if left:
        problems.append(f"{left} access item{'s still need' if left > 1 else ' still needs'} a decision.")
    problems += [f"Unresolved conflict: {c}." for c in unresolved_conflicts(us)]
    return problems
