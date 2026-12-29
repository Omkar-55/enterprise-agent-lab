from pathlib import Path

from access_provisioning_agent.apps.data import EMPLOYEES, EVENTS, fresh
from access_provisioning_agent.policy import Policy, end_state, make_plan

POLICY = Policy.load(Path(__file__).parents[1] / "access_policy.yaml")


def test_plan_for_todays_events():
    plan = make_plan(POLICY, EMPLOYEES, EVENTS, fresh())
    keys = [s.key() for s in plan.steps]
    d = "@orbisfreight.example"
    assert keys == [
        ("ledgerly", "invite", f"ananya.rao{d}", "AP Clerk"), ("tracklane", "invite", f"ananya.rao{d}", "Member"),
        ("tracklane", "invite", f"kabir.shah{d}", "Member"),
        ("ledgerly", "set_role", f"meera.iyer{d}", "Approver"), ("tracklane", "set_role", f"meera.iyer{d}", "Manager"),
        ("ledgerly", "deactivate", f"rohit.menon{d}", None), ("tracklane", "deactivate", f"rohit.menon{d}", None),
    ]
    assert [s.id for s in plan.steps if s.needs_approval] == ["S4", "S6", "S7"]


def test_hr_note_request_and_drift_are_flagged_not_planned():
    plan = make_plan(POLICY, EMPLOYEES, EVENTS, fresh())
    kinds = {(f.kind, f.email.split("@")[0]) for f in plan.flags}
    assert kinds == {("request_outside_policy", "kabir.shah"), ("drift", "sanjay.pillai")}
    assert not any(s.role == "Admin" for s in plan.steps)


def test_unknown_job_role_and_orphan_account():
    events = [{**EVENTS[0], "to_role": "Data Scientist"}]
    accounts = fresh()
    accounts["tracklane"].append({"email": "contractor@elsewhere.example", "role": "Member", "status": "Active"})
    plan = make_plan(POLICY, EMPLOYEES, events, accounts)
    assert {f.kind for f in plan.flags} >= {"unknown_role", "orphan"}
    assert not [s for s in plan.steps if s.email.startswith("ananya")]


def test_mover_out_of_finance_loses_ledgerly():
    events = [{"id": "E-9", "type": "Mover", "name": "Meera Iyer", "email": "meera.iyer@orbisfreight.example",
               "from_role": "Finance Analyst", "to_role": "Engineer", "ticket": "HR-1", "notes": ""}]
    plan = make_plan(POLICY, EMPLOYEES, events, fresh())
    assert [s.key()[:2] for s in plan.steps] == [("ledgerly", "deactivate")]


def test_end_state():
    plan = make_plan(POLICY, EMPLOYEES, EVENTS, fresh())
    after = fresh()
    after["ledgerly"][1]["role"] = "Approver"
    after["tracklane"] = [m for m in after["tracklane"] if not m["email"].startswith("rohit")]
    s = {x.id: x for x in plan.steps}
    assert end_state(s["S4"], after) and end_state(s["S7"], after)
    assert not end_state(s["S1"], after) and not end_state(s["S6"], after)
