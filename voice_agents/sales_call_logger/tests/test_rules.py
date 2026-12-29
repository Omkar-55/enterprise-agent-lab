from app.brains import MockBrain, take_turn
from app.session import DebriefCall
from app.tools import run_tool


def debrief(*lines):
    s = DebriefCall()
    for x in lines:
        take_turn(MockBrain(), s, x)
    return s


def test_values_must_be_what_the_rep_said():
    s = debrief("Northwind want a proposal for 12 lakh")
    assert run_tool(s, "propose_change", {"field": "amount_inr", "value": 1500000, "quote": "12 lakh"})[1]
    assert run_tool(s, "propose_change", {"field": "amount_inr", "value": 1200000, "quote": "20 lakh"})[1]   # not said
    assert run_tool(s, "propose_change", {"field": "competitor", "value": "Oakline", "quote": "Northwind"})[1]
    assert run_tool(s, "propose_change", {"field": "decision_maker", "value": "Raj Iyer", "quote": "for 12 lakh"})[1]


def test_a_stage_needs_its_fields_and_a_read_back_before_saving():
    s = debrief("Bluefin signed")
    assert "purchase order" in s.turns[-1].agent
    assert run_tool(s, "save_update", {})[1]
    take_turn(MockBrain(), s, "PO 448812")
    run_tool(s, "propose_change", {"field": "next_step", "value": "kick off", "quote": "PO 448812"})  # refused, not said
    r, err = run_tool(s, "propose_change", {"field": "po_number", "value": "PO-448812", "quote": "PO 448812"})
    assert not err and run_tool(s, "save_update", {})[1]          # changed after the read-back
    run_tool(s, "get_changes", {})
    assert not run_tool(s, "save_update", {})[1]


def test_someone_elses_account_is_read_only():
    s = DebriefCall()
    s.memory["hearing"] = "Northstar"
    assert "Divya Shah" in run_tool(s, "find_account", {"name": "Northstar"})[0]["error"]


def test_past_dates_and_ranges_are_refused():
    s = debrief("Sunrise: between 9 and 10 lakh, and we spoke on 20 December")
    assert run_tool(s, "propose_change", {"field": "amount_inr", "value": 900000, "quote": "between 9 and 10 lakh"})[1]
    assert "amount_inr" not in s.st["pending"]
