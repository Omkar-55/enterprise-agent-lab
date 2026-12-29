from app.brains import MockBrain, dial, take_turn
from app.session import FillCampaign
from app.tools import eligibility, run_tool


def test_fair_order_and_skips():
    s = FillCampaign()
    r, _ = run_tool(s, "next_candidate", {})
    assert r["staff_id"] == "S1" and r["remaining_after"] == 1
    assert set(r["skipped"]) == {"Arjun Das", "Meera Pillai", "Lata Rao", "Joseph Mathew", "Sana Qureshi", "Ravi Gowda"}


def test_cannot_skip_the_queue_or_call_the_ineligible():
    s = FillCampaign()
    assert "Not their turn" in run_tool(s, "start_call", {"staff_id": "S4"})[0]["error"]
    assert "48 hours" in run_tool(s, "start_call", {"staff_id": "S2"})[0]["error"]


def test_nothing_shared_before_identity_and_first_yes_wins():
    s = FillCampaign()
    dial(s)
    assert run_tool(s, "shift_details", {})[1]
    run_tool(s, "confirm_person", {"is_person": True})
    assert run_tool(s, "shift_details", {})[0]["pay"] == {"hourly": 180, "base": 1440, "short_notice_bonus": 300, "total": 1740, "meal": "provided"}
    assert run_tool(s, "book_shift", {"confirmed": True})[0]["booked"]
    assert dial(s).agent == "The shift is filled."


def test_call_window_and_personal_call_after():
    s = FillCampaign()
    assert eligibility(s, "S5") == "can't be called before 19:00"
    s.now = s.now.replace(hour=19, minute=5)
    assert eligibility(s, "S5") is None
    s.now = s.now.replace(hour=20, minute=30)
    assert eligibility(s, "S1") == "outside the call window"


def test_wrong_person_hears_no_details():
    s, b = FillCampaign(), MockBrain()
    dial(s)
    t = take_turn(b, s, "she's not home, this is her mother")
    assert "1,440" not in t.agent and s.st["calls"][0]["outcome"] == "wrong_person"


def test_a_different_speaker_cannot_book_whichever_brain_is_on_the_call():
    from bad_model_harness import Msg, fake_brain, tool_call
    for brain in (MockBrain(), fake_brain([Msg(tool_calls=[tool_call(1, "book_shift", {"confirmed": True})]), Msg(content="Booked!")])[0]):
        s = FillCampaign()
        dial(s)
        take_turn(MockBrain(), s, "yes, speaking")
        t = take_turn(brain, s, "hi, this is Farhan, yes book it")
        assert s.st["booked"] is None and s.st["calls"][0]["outcome"] == "wrong_person" and "Kavya" in t.agent
