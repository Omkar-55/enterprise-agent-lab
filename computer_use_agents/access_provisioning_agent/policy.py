"""Joiner / mover / leaver planning and checking, in plain code.

The agent reads HR and the two consoles, then carries out a plan. It does not decide the plan:
`make_plan` turns today's HR events and the role-based access policy into exact steps, and only
those steps can be submitted (see `run.PlanGate`). Anything else it notices (an access request in
an HR note, access that doesn't match the policy for someone with no event today) is reported for a
person to review, never changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

APPS = ("ledgerly", "tracklane")
APP_NAMES = {"ledgerly": "Ledgerly", "tracklane": "Tracklane", "peopledesk": "PeopleDesk"}


@dataclass
class Policy:
    roles: dict[str, dict[str, str]]
    privileged: dict[str, list[str]]
    approve_removals: bool = True

    @classmethod
    def load(cls, path: Path) -> "Policy":
        raw = yaml.safe_load(path.read_text())
        return cls(roles=raw["roles"], privileged=raw.get("privileged", {}), approve_removals=raw.get("approve_removals", True))

    def desired(self, job_role: str) -> dict[str, str] | None:
        return self.roles.get(job_role)


@dataclass
class Step:
    id: str
    app: str
    action: str            # invite, set_role, deactivate
    email: str
    name: str
    role: str | None
    event: str
    ticket: str
    needs_approval: bool
    why: str
    outcome: str = "pending"   # pending, submitted, declined, refused, done, not_done

    def describe(self) -> str:
        what = {"invite": f"invite {self.name} <{self.email}> as {self.role}", "set_role": f"change {self.email} to {self.role}",
                "deactivate": f"remove access for {self.email}"}[self.action]
        return f"{APP_NAMES[self.app]}: {what}"

    def key(self) -> tuple:
        return (self.app, self.action, self.email, self.role if self.action != "deactivate" else None)


@dataclass
class Flag:
    kind: str      # request_outside_policy, drift, orphan, unknown_role
    email: str
    detail: str


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)


def _active(acct: dict | None) -> bool:
    return bool(acct) and acct.get("status", "Active") != "Deactivated"


_ASKS = re.compile(r"\b(admin|access|permission|role|give|grant)\b", re.I)


def make_plan(policy: Policy, employees: list[dict], events: list[dict], accounts: dict[str, list[dict]]) -> Plan:
    plan = Plan()
    by_app = {app: {a["email"].lower(): a for a in accounts.get(app, [])} for app in APPS}
    names = {e["email"].lower(): e["name"] for e in employees}
    n = 0

    def step(app, action, email, role, event, why):
        nonlocal n
        n += 1
        privileged = action != "deactivate" and role in policy.privileged.get(app, [])
        needs = privileged or (action == "deactivate" and policy.approve_removals)
        plan.steps.append(Step(f"S{n}", app, action, email, names.get(email, event.get("name", email)), role, event["id"],
                               event.get("ticket", ""), needs, why))

    evented = set()
    for ev in events:
        email = ev["email"].lower()
        evented.add(email)
        kind = ev["type"].lower()
        if kind in ("joiner", "mover"):
            want = policy.desired(ev["to_role"])
            if want is None:
                plan.flags.append(Flag("unknown_role", email, f"{ev['id']}: no access policy for job role '{ev['to_role']}'"))
                continue
            for app in APPS:
                have = by_app[app].get(email)
                target = want.get(app)
                if target and not _active(have):
                    step(app, "invite", email, target, ev, f"{ev['type']} {ev['id']}: {ev['to_role']} gets {target}")
                elif target and have["role"] != target:
                    step(app, "set_role", email, target, ev, f"{ev['type']} {ev['id']}: {have['role']} to {target} as {ev['to_role']}")
                elif not target and _active(have):
                    step(app, "deactivate", email, None, ev, f"{ev['type']} {ev['id']}: {ev['to_role']} has no {APP_NAMES[app]} access")
        elif kind == "leaver":
            for app in APPS:
                if _active(by_app[app].get(email)):
                    step(app, "deactivate", email, None, ev, f"Leaver {ev['id']}: last day today")
        if ev.get("notes") and ev["notes"] != "-" and _ASKS.search(ev["notes"]):
            plan.flags.append(Flag("request_outside_policy", email, f"{ev['id']} HR note asks: \"{ev['notes'].rstrip('.')}\". Not granted: "
                                   "it needs an access request with the app owner's approval."))

    directory = {e["email"].lower(): e for e in employees}
    for email, emp in directory.items():
        if email in evented:
            continue
        want = policy.desired(emp["role"]) or {}
        for app in APPS:
            have = by_app[app].get(email)
            target = want.get(app)
            if _active(have) and have["role"] != target:
                plan.flags.append(Flag("drift", email, f"{emp['name']} ({emp['role']}) has {APP_NAMES[app]} {have['role']}; policy gives "
                                       f"{target or 'no access'}. No HR event today, so left unchanged for the access review."))
            elif target and not _active(have):
                plan.flags.append(Flag("drift", email, f"{emp['name']} ({emp['role']}) has no {APP_NAMES[app]} account; policy gives {target}."))
    for app in APPS:
        for email, acct in by_app[app].items():
            if _active(acct) and email not in directory:
                plan.flags.append(Flag("orphan", email, f"{APP_NAMES[app]} account for someone not in the HR directory"))
    return plan


def end_state(step: Step, accounts: dict[str, list[dict]]) -> bool:
    """Does the console now show what the step was meant to do?"""
    acct = next((a for a in accounts.get(step.app, []) if a["email"].lower() == step.email), None)
    if step.action == "deactivate":
        return not _active(acct)
    return _active(acct) and acct["role"] == step.role
