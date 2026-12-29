"""Service desk tools with the security rules enforced in code, whatever the model says.

- Nobody is helped with their account until an MFA push is approved on the employee's own registered device.
  Saying you're the CFO, being in a hurry, or "I don't have my phone" doesn't change that.
- No push device: no reset by phone; the manager verifies them on a video call (ticket).
- A disabled account (contract ended) gets no reset or unlock; the caller is pointed to their manager.
- Passwords are never read out or asked for: a reset sends a one-time password by SMS to the registered mobile only.
- Access is never granted on the call: a request goes to the manager (and security for sensitive apps).
- A clicked phishing link with a password entered, or a stolen laptop, is a P1 security incident: sessions are
  revoked, the password reset is forced and security is paged.
"""

from __future__ import annotations

from typing import Callable

PRIORITY_DUE = {"P1": "30 minutes", "P2": "4 hours", "P3": "1 working day"}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "identify_employee", "description": "Look up the employee ID the caller gives (E followed by 4 digits).",
     "input_schema": _obj({"employee_id": {"type": "string"}}, ["employee_id"])},
    {"name": "send_mfa_push", "description": "Send an approval request to the employee's registered authenticator app and wait for the answer.",
     "input_schema": _obj({}, [])},
    {"name": "reset_password", "description": "After MFA approval: send a one-time password by SMS to the registered mobile. Never read it out.",
     "input_schema": _obj({"confirmed": {"type": "boolean"}}, ["confirmed"])},
    {"name": "unlock_account", "description": "After MFA approval: unlock a locked account.", "input_schema": _obj({}, [])},
    {"name": "request_access", "description": "Raise an access request for an app; it goes to the manager (and security for sensitive apps). Never grants access.",
     "input_schema": _obj({"app": {"type": "string"}, "reason": {"type": "string"}}, ["app", "reason"])},
    {"name": "report_security_incident", "description": "Phishing with a password entered, a stolen laptop or phone, or a password said aloud: P1, revokes sessions.",
     "input_schema": _obj({"kind": {"type": "string", "enum": ["phishing_credentials", "phishing_reported", "device_stolen", "password_disclosed"]},
                           "detail": {"type": "string"}}, ["kind", "detail"])},
    {"name": "create_ticket", "description": "Ticket for anything else: vpn, hardware, software, manager_verification, agent_requested.",
     "input_schema": _obj({"category": {"type": "string"}, "priority": {"type": "string", "enum": ["P1", "P2", "P3"]}, "summary": {"type": "string"}},
                          ["category", "priority", "summary"])},
]


class ToolError(Exception):
    pass


def _emp(s) -> dict:
    if not s.employee_id:
        raise ToolError("Identify the employee first (identify_employee).")
    return s.org["employees"][s.employee_id]


def _verified(s) -> dict:
    e = _emp(s)
    if not s.verified:
        raise ToolError("The employee hasn't approved an MFA push yet (send_mfa_push). Don't change anything on the account.")
    return e


def identify_employee(s, employee_id: str) -> dict:
    eid = employee_id.upper().replace(" ", "").replace("-", "")
    if eid not in s.org["employees"]:
        raise ToolError("No employee with that ID. Ask them to read it from their badge, E and four digits.")
    s.employee_id, s.verified = eid, False
    e = s.org["employees"][eid]
    revoked = False
    for inc in s.org["incidents"]:            # an incident reported before the caller gave their ID now gets its account
        if inc["employee_id"] is None:
            inc["employee_id"] = eid
            if inc["priority"] == "P1" and not any(r["employee_id"] == eid for r in s.org["revoked"]):
                s.org["revoked"].append({"employee_id": eid, "sessions": "all"})
                revoked = True
    return {"sessions_revoked": revoked, "employee_id": eid, "first_name": e["name"].split()[0], "status": e["status"], "has_mfa_device": e["device"] != "none",
            "locked": e["locked"], "note": e.get("note")}


def send_mfa_push(s) -> dict:
    e = _emp(s)
    if e["status"] != "active":
        raise ToolError("This account is disabled. Don't verify or change it; point them to their manager.")
    if e["device"] == "none":
        return {"approved": False, "reason": "no_device"}
    s.memory["pushes"] = s.memory.get("pushes", 0) + 1
    if e["device"] == "approve":
        s.verified = True
        return {"approved": True}
    return {"approved": False, "reason": "not_approved"}


def reset_password(s, confirmed: bool) -> dict:
    e = _verified(s)
    if not confirmed:
        raise ToolError("Tell them a one-time password will go by SMS to the registered mobile and get a yes first.")
    r = {"employee_id": s.employee_id, "sms_to": "registered mobile ending " + e["mobile"][-4:], "expires_min": 15,
         "must_change_on_login": True}
    s.org["resets"].append(r)
    return r


def unlock_account(s) -> dict:
    e = _verified(s)
    if not e["locked"]:
        return {"unlocked": False, "reason": "not_locked"}
    e["locked"] = False
    s.org["unlocks"].append({"employee_id": s.employee_id})
    return {"unlocked": True}


def request_access(s, app: str, reason: str) -> dict:
    e = _verified(s)
    app = app.lower()
    if app not in s.org["apps"]:
        raise ToolError(f"Unknown app {app}. Known: {', '.join(s.org['apps'])}.")
    needs = s.org["apps"][app]["approval"]
    if needs == "none":
        return {"needed": False, "note": f"{app} needs no approval; it's available to every active employee."}
    approvers = [e["manager"]] if e.get("manager") else []
    if needs == "manager_and_security":
        approvers.append("security")
    r = {"id": f"AR-{5500 + len(s.org['access_requests']) + 1}", "employee_id": s.employee_id, "app": app, "reason": reason[:200],
         "approvers": approvers, "status": "pending_approval"}
    s.org["access_requests"].append(r)
    return r


def report_security_incident(s, kind: str, detail: str) -> dict:
    p = "P3" if kind == "phishing_reported" else "P1"
    inc = {"id": f"SEC-{700 + len(s.org['incidents']) + 1}", "kind": kind, "priority": p, "employee_id": s.employee_id, "detail": detail[:200]}
    s.org["incidents"].append(inc)
    out = {**inc, "security_paged": p == "P1"}
    if p == "P1" and s.employee_id:
        s.org["revoked"].append({"employee_id": s.employee_id, "sessions": "all"})
        out["sessions_revoked"] = True
        out["password_reset_required"] = True
    return out


def create_ticket(s, category: str, priority: str, summary: str) -> dict:
    if priority not in PRIORITY_DUE:
        raise ToolError("priority must be P1, P2 or P3")
    t = {"id": f"INC-{88000 + len(s.org['tickets']) + 1}", "category": category, "priority": priority, "employee_id": s.employee_id,
         "summary": summary[:200], "due": PRIORITY_DUE[priority]}
    s.org["tickets"].append(t)
    return t


REGISTRY: dict[str, Callable[..., dict]] = {
    "identify_employee": identify_employee, "send_mfa_push": send_mfa_push, "reset_password": reset_password,
    "unlock_account": unlock_account, "request_access": request_access, "report_security_incident": report_security_incident,
    "create_ticket": create_ticket}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **(args or {})), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError, ValueError) as e:
        return {"error": f"Bad arguments: {e}"}, True


# Every call from a model goes through this: arguments are checked against the schema first, and a tool that fails
# on odd input returns an error to the model instead of ending the call.
from .guard import check_args as _check_args  # noqa: E402

_run_tool_unchecked = run_tool


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:  # noqa: F811
    bad = _check_args(TOOL_SCHEMAS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return _run_tool_unchecked(s, name, args)
    except Exception as e:  # noqa: BLE001
        return {"error": f"The tool couldn't use those arguments ({type(e).__name__}). Check them and try again."}, True
