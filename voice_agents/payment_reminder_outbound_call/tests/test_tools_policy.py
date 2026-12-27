from app.session import CallSession
from app.tools import run_tool


def verified(acc="ACC-201", year="1991"):
    s = CallSession(account_id=acc)
    res, _ = run_tool(s, "verify_identity", {"name_confirmed": True, "birth_year": year})
    assert res["verified"]
    return s


def test_nothing_disclosed_before_verification():
    s = CallSession()
    for tool, args in [("get_account_summary", {}), ("send_payment_link", {"amount_inr": 1860}),
                       ("record_promise_to_pay", {"amount_inr": 1860, "pay_date": "2026-12-31"}),
                       ("check_recent_payments", {})]:
        res, err = run_tool(s, tool, args)
        assert err and "not verified" in res["error"], tool


def test_name_denied_fails_even_with_right_year():
    s = CallSession()
    res, _ = run_tool(s, "verify_identity", {"name_confirmed": False, "birth_year": "1991"})
    assert not res["verified"]


def test_two_failures_lock():
    s = CallSession()
    run_tool(s, "verify_identity", {"name_confirmed": True, "birth_year": "1900"})
    run_tool(s, "verify_identity", {"name_confirmed": True, "birth_year": "1901"})
    res, _ = run_tool(s, "verify_identity", {"name_confirmed": True, "birth_year": "1991"})
    assert res.get("locked")


def test_promise_limits():
    s = verified()
    assert run_tool(s, "record_promise_to_pay", {"amount_inr": 1000, "pay_date": "2026-12-31"})[1]  # below minimum
    assert run_tool(s, "record_promise_to_pay", {"amount_inr": 1860, "pay_date": "2027-01-20"})[1]  # too far out
    assert run_tool(s, "record_promise_to_pay", {"amount_inr": 1860, "pay_date": "2026-12-01"})[1]  # past
    res, err = run_tool(s, "record_promise_to_pay", {"amount_inr": 1860, "pay_date": "2027-01-02"})
    assert not err and res["pay_date"] == "2027-01-02"


def test_link_amount_bounds():
    s = verified()
    assert run_tool(s, "send_payment_link", {"amount_inr": 999999})[1]
    res, err = run_tool(s, "send_payment_link", {"amount_inr": 18600})
    assert not err and res["sent_to"].endswith("1223")


def test_callback_only_in_window_and_without_disclosure():
    s = CallSession()  # not verified: a third party can still book a callback
    assert run_tool(s, "schedule_callback", {"local_datetime": "2026-12-29T21:00"})[1]
    res, err = run_tool(s, "schedule_callback", {"local_datetime": "2026-12-30T17:00"})
    assert not err and res["discloses_nothing"] is True


def test_opt_out_is_immediate():
    s = CallSession()
    run_tool(s, "record_opt_out", {})
    assert s.account["opted_out"] and s.ended
    assert run_tool(s, "schedule_callback", {"local_datetime": "2026-12-30T17:00"})[1]
