"""People, catalogs and approval policy for an employee service desk (fictional company).

Approval chains are policy, not model output: `route()` decides who approves
what, in which order, and enforces segregation of duties.
"""

from __future__ import annotations

from dataclasses import dataclass

PEOPLE = {
    "priya": {"name": "Priya Sharma", "title": "Financial Analyst", "dept": "Finance", "manager": "arjun"},
    "arjun": {"name": "Arjun Mehta", "title": "Finance Manager", "dept": "Finance", "manager": "nisha"},
    "kavya": {"name": "Kavya Rao", "title": "CRM Platform Owner", "dept": "IT", "manager": "nisha"},
    "rohan": {"name": "Rohan Das", "title": "IT Asset Manager", "dept": "IT", "manager": "nisha"},
    "nisha": {"name": "Nisha Iyer", "title": "VP Operations", "dept": "Operations", "manager": ""},
}
REQUESTER = "priya"  # the demo's logged-in employee

APPS = {
    "salesforce": {"label": "Salesforce (CRM)", "owner": "kavya", "sensitive": True,
                   "roles": ["Read only", "Pipeline editor", "Admin"]},
    "tableau": {"label": "Tableau", "owner": "kavya", "sensitive": False, "roles": ["Viewer", "Creator"]},
    "sap_fi": {"label": "SAP Finance (FI)", "owner": "rohan", "sensitive": True,
               "roles": ["Display", "Journal entry", "Approver"]},
    "figma": {"label": "Figma", "owner": "rohan", "sensitive": False, "roles": ["Viewer", "Editor"]},
}
HARDWARE = {
    "laptop_std": {"label": "Standard laptop (14-inch)", "cost": 78_000},
    "laptop_pro": {"label": "Performance laptop (16-inch)", "cost": 1_65_000},
    "monitor": {"label": "27-inch monitor", "cost": 21_000},
    "headset": {"label": "Noise-cancelling headset", "cost": 9_500},
}
LEAVE_TYPES = {"earned": "Earned leave", "sick": "Sick leave", "casual": "Casual leave"}
LEAVE_BALANCE = {"earned": 12, "sick": 6, "casual": 3}
FINANCE_THRESHOLD = 1_00_000  # hardware above this needs the VP
ADMIN_ROLES = {"Admin", "Approver"}  # privileged roles also need the VP


@dataclass
class Step:
    role: str  # who in words, e.g. "Manager"
    person: str  # person id
    reason: str
    state: str = "pending"  # pending | waiting | approved | rejected
    comment: str = ""

    def label(self) -> str:
        return f"{self.role}: {PEOPLE[self.person]['name']}"


def route(kind: str, details: dict, requester: str = REQUESTER) -> list[Step]:
    manager = PEOPLE[requester]["manager"]
    steps = [Step("Manager", manager, "Every request needs the requester's manager.")]
    if kind == "access":
        app = APPS[details["app"]]
        if app["sensitive"]:
            steps.append(Step("App owner", app["owner"], f"{app['label']} holds customer or financial data."))
        if details.get("role") in ADMIN_ROLES:
            steps.append(Step("VP", "nisha", f"'{details['role']}' is a privileged role."))
    elif kind == "hardware":
        steps.append(Step("IT assets", "rohan", "IT checks stock and refresh eligibility."))
        if HARDWARE[details["item"]]["cost"] > FINANCE_THRESHOLD:
            steps.append(Step("VP", "nisha", f"Cost is above ₹{FINANCE_THRESHOLD:,}."))
    # Segregation of duties: nobody approves their own request; skip-level takes over.
    for s in steps:
        if s.person == requester:
            s.person, s.reason = PEOPLE[requester]["manager"] or "nisha", s.reason + " (reassigned: can't self-approve)"
    # Collapse duplicate approvers (one person shouldn't approve twice).
    seen, out = set(), []
    for s in steps:
        if s.person not in seen:
            out.append(s)
            seen.add(s.person)
    out[0].state = "waiting"
    return out


def validate(kind: str, d: dict, balance: dict | None = None) -> list[str]:
    """Server-side checks. `balance` is the requester's current leave balance."""
    balance = LEAVE_BALANCE if balance is None else balance
    problems: list[str] = []
    if kind == "access":
        app = APPS.get(d.get("app", ""))
        if not app:
            problems.append("Pick an application.")
        elif d.get("role") not in app["roles"]:
            problems.append(f"Pick a role for {app['label']}.")
        if len(d.get("reason", "").strip()) < 15:
            problems.append("Say why you need access (at least 15 characters).")
    elif kind == "hardware":
        if d.get("item") not in HARDWARE:
            problems.append("Pick an item.")
        if len(d.get("reason", "").strip()) < 10:
            problems.append("Say what's wrong or why you need it.")
    elif kind == "leave":
        if d.get("leave_type") not in LEAVE_TYPES:
            problems.append("Pick a leave type.")
        try:
            days = int(float(d.get("days") or 0))
        except (TypeError, ValueError):
            days = 0
        if days <= 0:
            problems.append("Enter the number of working days.")
        elif d.get("leave_type") in balance and days > balance[d["leave_type"]]:
            problems.append(f"You have {balance[d['leave_type']]} days of {LEAVE_TYPES[d['leave_type']].lower()} "
                            f"left; you asked for {days}.")
        if not d.get("start"):
            problems.append("Pick a start date.")
    else:
        problems.append("Unknown request type.")
    return problems
