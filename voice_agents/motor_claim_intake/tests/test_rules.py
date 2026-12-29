from app.data import NOW
from app.extract import drivable, injuries, location, policy_ref, when
from app.session import ClaimCall
from app.tools import run_tool


def verified(ref="MP-50112", l4="1122"):
    s = ClaimCall()
    assert run_tool(s, "verify_policy", {"reference": ref, "mobile_last4": l4})[0]["verified"]
    return s


def fill(s, **kw):
    base = {"type": "collision", "date": "2026-12-28", "location": "MG Road", "injuries": False, "drivable": True}
    base.update(kw)
    run_tool(s, "record_details", base)


def test_extraction():
    assert policy_ref("K A zero five M N double two three one") == ("vehicle", "KA05MN2231")
    assert policy_ref("policy M P five zero one one two") == ("policy", "MP-50112")
    assert when("ten days ago", NOW) == "2026-12-19" and when("last night", NOW) == "2026-12-28"
    assert location("a bus hit it on NH 48 yesterday") == "NH 48" and location("it was parked outside my house") == "the caller's home"
    assert injuries("the rider is fine") is False and injuries("my friend is bleeding") is True
    assert drivable("it won't start") is False and drivable("yes my car drives") is True


def test_verification_and_lockout():
    s = ClaimCall()
    assert run_tool(s, "verify_policy", {"reference": "MP-50112", "mobile_last4": "0000"})[1]
    assert run_tool(s, "verify_policy", {"reference": "MP-50112", "mobile_last4": "9999"})[1]
    assert "Too many" in run_tool(s, "verify_policy", {"reference": "MP-50112", "mobile_last4": "1122"})[0]["error"]


def test_lapsed_and_third_party_only():
    s = verified("MP-50190", "3344")
    assert run_tool(s, "check_cover", {})[0] == {"can_claim": False, "reason": "lapsed", "ended": "2026-12-10"}
    s = verified("MP-50147", "2233")
    fill(s)
    assert "Third-party-only" in run_tool(s, "register_claim", {"confirmed": True})[0]["error"]
    run_tool(s, "record_details", {"other_vehicle": "KA01EX4521"})
    assert run_tool(s, "register_claim", {"confirmed": True})[0]["kind"] == "third_party_liability"


def test_required_facts_fir_and_yes():
    s = verified()
    fill(s, type="theft")
    assert "fir_number" in run_tool(s, "register_claim", {"confirmed": True})[0]["error"]
    run_tool(s, "record_details", {"fir_number": "4471"})
    assert run_tool(s, "register_claim", {"confirmed": False})[1]
    assert run_tool(s, "register_claim", {"confirmed": True})[0]["claim_id"].startswith("CLM-")
    assert run_tool(verified(), "record_details", {"date": "2027-01-05"})[1]   # future dates refused


def test_review_flags_are_internal():
    s = verified("MP-50231", "5566")
    fill(s, date="2026-12-15")
    res, _ = run_tool(s, "register_claim", {"confirmed": True})
    assert s.books["claims"][0]["review_flags"] == ["reported_late", "third_claim_this_year"]
    assert "review_flags" not in res and "flag" not in str(res["next"])


def test_tow_only_when_not_drivable():
    s = verified()
    fill(s)
    assert run_tool(s, "arrange_tow", {"pickup": "MG Road"})[1]
    run_tool(s, "record_details", {"drivable": False})
    assert run_tool(s, "arrange_tow", {"pickup": "MG Road"})[0]["garage"].startswith("Lakshmi")
