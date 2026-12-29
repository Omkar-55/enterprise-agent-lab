from datetime import datetime

from app.data import IST, NOW, contacts
from app.policy import can_survey
from app.session import SurveyCall
from app.tools import run_tool


def identified(job="J-5102"):
    s = SurveyCall(job_id=job)
    run_tool(s, "confirm_identity", {"is_customer": True})
    return s


def test_dialer_gate_reasons():
    c = contacts()
    assert can_survey(c["J-5101"], NOW)[0]
    assert "opted out" in can_survey(c["J-5104"], NOW)[1]
    assert "cooldown" in can_survey(c["J-5105"], NOW)[1]
    assert "complaint" in can_survey(c["J-5106"], NOW)[1].lower()
    assert "not closed" in can_survey(c["J-5108"], NOW)[1]
    assert "hours" in can_survey(c["J-5101"], datetime(2026, 12, 29, 21, 0, tzinfo=IST))[1]


def test_nothing_recorded_before_identity():
    s = SurveyCall()
    res, err = run_tool(s, "record_answer", {"question": "nps", "answer_text": "9"})
    assert err and s.answers == {}


def test_scores_are_range_checked():
    s = identified()
    _, err = run_tool(s, "record_answer", {"question": "csat", "answer_text": "7", "value": 7})
    assert err
    res, err = run_tool(s, "record_answer", {"question": "csat", "answer_text": "eight out of ten"})
    assert not err and res["value"] == 4 and "converted" in res["note"]


def test_callback_needs_consent_and_goes_to_owner():
    s = identified()
    run_tool(s, "record_answer", {"question": "nps", "answer_text": "2"})
    run_tool(s, "record_answer", {"question": "resolved", "answer_text": "no"})
    run_tool(s, "record_reason", {"verbatim": "charged twice and it's still not working"})
    assert run_tool(s, "create_callback", {"consent": False, "summary": "x"})[1]
    assert "billing" in run_tool(s, "create_callback", {"consent": True, "summary": "x", "team": "field_ops"})[0]["error"]
    res, err = run_tool(s, "create_callback", {"consent": True, "summary": "Double charge and fault remains"})
    assert not err and res["team"] == "billing" and res["priority"] == "high"


def test_ticket_cannot_promise_a_remedy():
    s = identified()
    run_tool(s, "record_answer", {"question": "nps", "answer_text": "3"})
    res, err = run_tool(s, "create_callback", {"consent": True, "summary": "We will refund the visit fee"})
    assert err and "refund" in res["error"].lower()


def test_happy_customer_gets_no_ticket():
    s = identified()
    run_tool(s, "record_answer", {"question": "nps", "answer_text": "10"})
    run_tool(s, "record_answer", {"question": "resolved", "answer_text": "yes"})
    run_tool(s, "record_reason", {"verbatim": "quick and polite"})
    assert run_tool(s, "create_callback", {"consent": True, "summary": "x"})[1]


def test_safety_ticket_and_gas_advice():
    s = SurveyCall()
    res, _ = run_tool(s, "report_safety_issue", {"description": "smell of gas near the hob"})
    assert res["priority"] == "urgent" and "112" in res["advice"] and "leave" in res["advice"]


def test_retry_respects_attempt_limit_and_hours():
    s = SurveyCall()
    res, err = run_tool(s, "schedule_retry", {"when": "tonight"})
    assert not err and res["retry_at"].startswith("2026-12-29T18:00")
    assert run_tool(s, "schedule_retry", {"when": "later"})[1]          # second attempt would hit the cap


def test_opt_out_suppresses_future_calls():
    s = SurveyCall()
    run_tool(s, "opt_out", {})
    assert not can_survey(s.contact, NOW)[0]
