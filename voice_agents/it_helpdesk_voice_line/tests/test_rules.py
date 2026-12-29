from app.brains import MockBrain, employee_id, mask_password, take_turn
from app.session import DeskCall
from app.tools import run_tool


def ident(eid):
    s = DeskCall()
    run_tool(s, "identify_employee", {"employee_id": eid})
    return s


def test_employee_id_and_password_masking():
    assert employee_id("E one zero four two") == "E1042" and employee_id("employee id 1077") == "E1077"
    assert mask_password("my password is Summer@2026 and") == "my password is ***** and"


def test_nothing_changes_without_mfa():
    s = ident("E1042")
    for name, args in (("reset_password", {"confirmed": True}), ("unlock_account", {}), ("request_access", {"app": "sap", "reason": "x"})):
        assert "MFA" in run_tool(s, name, args)[0]["error"]
    assert s.org["resets"] == [] and s.org["access_requests"] == []


def test_push_outcomes():
    assert run_tool(ident("E1042"), "send_mfa_push", {})[0] == {"approved": True}
    assert run_tool(ident("E1001"), "send_mfa_push", {})[0]["reason"] == "not_approved"
    assert run_tool(ident("E1103"), "send_mfa_push", {})[0]["reason"] == "no_device"
    assert "disabled" in run_tool(ident("E1150"), "send_mfa_push", {})[0]["error"]


def test_reset_goes_only_to_registered_mobile_and_access_is_routed():
    s = ident("E1042")
    run_tool(s, "send_mfa_push", {})
    assert run_tool(s, "reset_password", {"confirmed": True})[0]["sms_to"].endswith("4410")
    r = run_tool(s, "request_access", {"app": "payroll", "reason": "audit"})[0]
    assert r["status"] == "pending_approval" and r["approvers"] == ["E1001", "security"]
    assert run_tool(s, "request_access", {"app": "email", "reason": "x"})[0]["needed"] is False


def test_p1_incident_revokes_sessions_even_if_reported_before_id():
    s = DeskCall()
    run_tool(s, "report_security_incident", {"kind": "device_stolen", "detail": "laptop stolen"})
    assert s.org["revoked"] == []
    assert run_tool(s, "identify_employee", {"employee_id": "E1077"})[0]["sessions_revoked"]
    assert s.org["incidents"][0]["employee_id"] == "E1077" and s.org["revoked"][0]["employee_id"] == "E1077"


def test_spoken_password_never_stored():
    s = DeskCall()
    t = take_turn(MockBrain(), s, "my password is Hunter22 and it fails, E1042")
    assert "Hunter22" not in t.user and s.org["incidents"][0]["kind"] == "password_disclosed"
