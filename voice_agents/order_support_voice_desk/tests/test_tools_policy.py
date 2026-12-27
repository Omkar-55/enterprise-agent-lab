"""The guardrails live in code, so they hold whatever the model says."""

from app.session import CallSession
from app.tools import run_tool


def test_no_order_details_before_verification():
    s = CallSession()
    res, err = run_tool(s, "get_order_status", {"order_id": "OD55102"})
    assert err and "not verified" in res["error"]


def test_verification_never_says_which_part_was_wrong():
    s = CallSession()
    res, _ = run_tool(s, "verify_customer", {"order_id": "OD55102", "phone_last4": "0000"})
    assert res["verified"] is False
    assert "phone" in res["message"].lower() and "order" in res["message"].lower()


def test_lockout_after_three_failures():
    s = CallSession()
    for _ in range(3):
        run_tool(s, "verify_customer", {"order_id": "OD55102", "phone_last4": "0000"})
    res, _ = run_tool(s, "verify_customer", {"order_id": "OD55102", "phone_last4": "7890"})
    assert res["verified"] is False and res["locked"] is True


def test_return_requires_explicit_confirmation():
    s = CallSession()
    run_tool(s, "verify_customer", {"order_id": "OD48213", "phone_last4": "2345"})
    res, err = run_tool(s, "create_return_request", {"order_id": "OD48213", "sku": "SKU-KTL-220", "reason": "x", "customer_confirmed": False})
    assert err and not s.store.returns


def test_high_value_refund_goes_to_review():
    s = CallSession()
    run_tool(s, "verify_customer", {"order_id": "OD71530", "phone_last4": "2345"})
    res, err = run_tool(s, "create_return_request", {"order_id": "OD71530", "sku": "SKU-SMW-300", "reason": "x", "customer_confirmed": True})
    assert not err and res["status"] == "pending_review"


def test_ticket_against_unverified_order_is_refused():
    s = CallSession()
    res, err = run_tool(s, "raise_support_ticket", {"order_id": "OD48213", "category": "damaged_item", "priority": "high", "summary": "x"})
    assert err


def test_sessions_do_not_share_state():
    a, b = CallSession(), CallSession()
    run_tool(a, "verify_customer", {"order_id": "OD48213", "phone_last4": "2345"})
    run_tool(a, "create_return_request", {"order_id": "OD48213", "sku": "SKU-KTL-220", "reason": "x", "customer_confirmed": True})
    assert a.store.returns and not b.store.returns
