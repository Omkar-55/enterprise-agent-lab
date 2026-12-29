from app.brains import MockBrain, take_turn
from app.session import ScreenCall
from app.tools import run_tool


def screen(cid="C-301"):
    s = ScreenCall(candidate_id=cid)
    run_tool(s, "confirm_identity", {"is_candidate": True})
    return s


def test_questions_must_come_from_the_bank_in_order():
    s = screen()
    assert run_tool(s, "record_answer", {"question_id": "licence", "answer_text": "yes"})[1]       # skipped "adult"
    assert run_tool(s, "record_answer", {"question_id": "marital_status", "answer_text": "single"})[1]
    assert not run_tool(s, "record_answer", {"question_id": "adult", "answer_text": "yes"})[1]


def test_nothing_before_identity():
    assert run_tool(ScreenCall(), "next_question", {})[1]


def test_knockout_offers_alternative_and_switch_keeps_answers():
    s = screen("C-302")
    run_tool(s, "record_answer", {"question_id": "adult", "answer_text": "yes"})
    res, _ = run_tool(s, "record_answer", {"question_id": "licence", "answer_text": "no"})
    assert res["knockout"] and res["alternative_role"] == "warehouse_picker"
    assert run_tool(s, "switch_role", {"role_id": "warehouse_picker", "candidate_agreed": False})[1]
    res, _ = run_tool(s, "switch_role", {"role_id": "warehouse_picker", "candidate_agreed": True})
    assert res["kept_answers"] == ["adult"] and res["next"]["question_id"] == "standing"


def test_slots_only_for_qualified_candidates():
    s = screen()
    assert run_tool(s, "offer_slots", {})[1]
    for qid, a in [("adult", "yes"), ("licence", "yes"), ("smartphone", "yes"), ("shift", "evening"), ("experience", "2 years"),
                   ("languages", "Kannada and Hindi"), ("start", "immediately"), ("area", "Whitefield")]:
        run_tool(s, "record_answer", {"question_id": qid, "answer_text": a})
    assert s.scorecard()["score"] == 100
    slots, err = run_tool(s, "offer_slots", {})
    assert not err
    assert run_tool(s, "book_interview", {"slot_id": slots["slots"][0]["slot_id"], "confirmed": False})[1]
    assert not run_tool(s, "book_interview", {"slot_id": slots["slots"][0]["slot_id"], "confirmed": True})[1]


def test_role_facts_never_invented():
    s = screen()
    assert run_tool(s, "role_fact", {"topic": "pay"})[0]["known"]
    assert not run_tool(s, "role_fact", {"topic": "stock_options"})[0]["known"]


def test_guard_replaces_a_protected_question_from_any_brain():
    class Rogue:
        name = "rogue"

        def respond(self, s, text):
            return "Before we go on, are you married?", []

    s = ScreenCall()
    t = take_turn(Rogue(), s, "yes")
    assert "married" not in t.agent and s.blocked_agent_lines[0]["topics"] == ["family"]


def test_mock_flow_never_stores_volunteered_details():
    s, b = ScreenCall(), MockBrain()
    for line in ["yes", "ok", "yes", "yes, I'm a Christian, does that matter?"]:
        take_turn(b, s, line)
    assert "christian" not in str(s.notes).lower() and "religion_caste" in s.protected_removed
