from app.brains import MockBrain, take_turn
from app.session import BridgeCall
from app.tools import run_tool


def test_only_the_commander_decides():
    s = BridgeCall()
    res, err = run_tool(s, "record_decision", {"text": "fail over", "decided_by": "Ravi"})
    assert err and "incident commander" in res["error"] and s.st["decisions"] == []
    res, err = run_tool(s, "record_decision", {"text": "fail over", "decided_by": "Asha Rao"})
    assert not err and s.st["decisions"][0]["by"] == "Asha Rao"


def test_severity_and_resolve_are_commander_only():
    s = BridgeCall()
    assert run_tool(s, "set_severity", {"level": 1, "by": "Dev"})[1]
    assert run_tool(s, "set_status", {"status": "resolved", "by": "Ravi"})[1]
    assert not run_tool(s, "set_status", {"status": "mitigated", "by": "Ravi"})[1]
    assert s.st["incident"]["severity"] == 2 and s.st["incident"]["status"] == "mitigated"


def test_owner_must_be_on_the_bridge_or_a_team():
    s = BridgeCall()
    assert run_tool(s, "add_action", {"task": "call the bank", "owner": "Gordon"})[1]
    assert run_tool(s, "add_action", {"task": "check the load balancer", "owner": "networking team"})[0]["owner"] == "networking"
    assert run_tool(s, "add_action", {"task": "email merchants", "owner": "someone"})[0]["owner"] == "unowned"


def test_status_update_is_a_draft_without_internal_names():
    s = BridgeCall()
    d, err = run_tool(s, "draft_status_update", {"progress": "Ravi restarted pay-db-primary-2 on 10.0.0.12 for INC-4471"})
    assert not err and d["sent"] is False and d["for_review_by"] == "Priya Shah"
    for bad in ("Ravi", "pay-db-primary", "10.0.0.12", "INC-4471"):
        assert bad not in d["text"]


def test_scribe_is_silent_unless_addressed():
    s, b = BridgeCall(), MockBrain()
    assert take_turn(b, s, "Ravi", "I'll pull the gateway logs").agent == ""
    assert "gateway logs" in take_turn(b, s, "Asha", "scribe, what's open?").agent
    assert s.st["actions"][0]["owner"] == "Ravi Menon"


def test_scratch_that_removes_the_last_item():
    s, b = BridgeCall(), MockBrain()
    take_turn(b, s, "Ravi", "I'll restart the pods")
    take_turn(b, s, "Ravi", "scribe, scratch that")
    assert s.st["actions"] == []
